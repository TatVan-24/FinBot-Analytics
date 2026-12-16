from dataclasses import dataclass
from datetime import datetime, timezone

from repositories.chunk_repository import ChunkRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.deletion_operation_repository import DeletionOperationRepository
from repositories.document_repository import DocumentRepository
from repositories.ingestion_job_repository import IngestionJobRepository
from rag.indexing.store import SQLiteIndexStore
from storage.archive_storage import LocalArchiveStorage
from storage.local_file_storage import LocalFileStorage


class DeletionNotReadyError(RuntimeError):
    """Raised while previously admitted ingestion jobs are still draining."""


@dataclass(frozen=True)
class PurgeResult:
    status: str
    purged_vectors: int
    purged_chunks: int
    purged_jobs: int
    purged_file: bool
    source_sha256: str | None = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class PurgeService:
    """Archive, verify and purge one document under its deletion operation."""

    def __init__(
        self,
        *,
        operations: DeletionOperationRepository | None = None,
        documents: DocumentRepository | None = None,
        chunks: ChunkRepository | None = None,
        jobs: IngestionJobRepository | None = None,
        index_store: SQLiteIndexStore | None = None,
        source_storage: LocalFileStorage | None = None,
        archive_storage: LocalArchiveStorage | None = None,
    ):
        self.operations = operations or DeletionOperationRepository()
        self.documents = documents or DocumentRepository()
        self.chunks = chunks or ChunkRepository()
        self.jobs = jobs or IngestionJobRepository()
        self.index_store = index_store or SQLiteIndexStore()
        self.source_storage = source_storage or LocalFileStorage()
        self.archive_storage = archive_storage or LocalArchiveStorage()

    def execute(self, operation_id: str, owner_id: str) -> PurgeResult:
        operation = self.operations.get_by_id(operation_id, owner_id)
        if operation is None:
            raise LookupError("Deletion operation not found")

        if operation["status"] == "completed":
            return PurgeResult("completed", 0, 0, 0, False)

        now = _utc_now()
        running = self.operations.start_attempt(operation_id, owner_id, now)
        if running is None:
            gate = self.operations.get_gate(owner_id, operation_id)
            if gate is not None and gate["state"] == "draining":
                raise DeletionNotReadyError(
                    "Deletion is waiting for admitted ingestion jobs to drain"
                )
            raise DeletionNotReadyError(
                "Deletion operation is not ready for execution or retry"
            )

        document_id = running["document_id"]

        try:
            document = self.documents.get_by_id(document_id, owner_id)
            if document is None:
                raise RuntimeError(
                    "Document metadata is missing before purge completion"
                )

            source_path = self.source_storage.get_path(document["storage_key"])
            if source_path.is_file():
                source_bytes = self.source_storage.read(document["storage_key"])
                self.archive_storage.archive(
                    document_id=document_id,
                    filename=document["filename"],
                    content=source_bytes,
                )
            # If a previous attempt deleted the source but crashed before DB
            # finalization, the deterministic archive manifest is the retry source.
            manifest = self.archive_storage.verify(document_id)
            source_sha256 = manifest["sha256"]

            # Purge vectors from every generation before deleting source chunks.
            purged_vectors = self.index_store.delete_by_document(document_id)
            chunk_result = self.chunks.delete_by_document(
                document_id, owner_id, operation_id
            )
            if chunk_result.status != DocumentWriteStatus.UPDATED:
                raise RuntimeError("Backend chunk purge was rejected by the deletion gate")
            purged_chunks = chunk_result.data or 0

            job_result = self.jobs.delete_by_document(
                document_id, owner_id, operation_id
            )
            if job_result.status != DocumentWriteStatus.UPDATED:
                raise RuntimeError("Ingestion job purge was rejected by the deletion gate")
            purged_jobs = job_result.data or 0

            # A missing source is acceptable only after archive verification.
            purged_file = self.source_storage.delete(document["storage_key"])

            completed = self.operations.complete_and_release(
                operation_id=operation_id,
                document_id=document_id,
                owner_id=owner_id,
                source_sha256=source_sha256,
                now=_utc_now(),
            )
            if not completed:
                raise RuntimeError("Could not atomically finalize deletion operation")

            return PurgeResult(
                status="completed",
                purged_vectors=purged_vectors,
                purged_chunks=purged_chunks,
                purged_jobs=purged_jobs,
                purged_file=purged_file,
                source_sha256=source_sha256,
            )
        except Exception as exc:
            self.operations.mark_failed(
                operation_id=operation_id,
                owner_id=owner_id,
                error_message=str(exc),
                now=_utc_now(),
            )
            raise
