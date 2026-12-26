import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from core.config import get_settings
from core.database import get_db
from core.exceptions import AppException
from observability import log_event
from rag.indexing.generation import GenerationRepository
from rag.indexing.store import SQLiteIndexStore
from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.ingestion_batch_repository import (
    IngestionBatchRepository,
)
from repositories.rag_namespace_repository import RagNamespaceRepository


logger = logging.getLogger(__name__)


class IngestionBatchService:
    """Create batches and provision their fixed generations."""

    def __init__(
        self,
        batch_repo: IngestionBatchRepository | None = None,
        document_repo: DocumentRepository | None = None,
        namespace_repo: RagNamespaceRepository | None = None,
        index_store: SQLiteIndexStore | None = None,
        generation_repo: GenerationRepository | None = None,
    ) -> None:
        self.batch_repo = batch_repo or IngestionBatchRepository()
        self.document_repo = document_repo or DocumentRepository()
        self.namespace_repo = namespace_repo or RagNamespaceRepository()
        self.index_store = index_store or SQLiteIndexStore()
        self.generation_repo = generation_repo or GenerationRepository(
            self.index_store.db_path
        )

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_batch(
        self,
        *,
        owner_id: str,
        document_ids: list[str],
        namespace_id: str = "default",
    ) -> dict[str, Any]:
        if not document_ids:
            raise AppException(
                422,
                "EMPTY_BATCH_SELECTION",
                "At least one document must be selected.",
            )

        deduped_ids = list(dict.fromkeys(document_ids))

        # Verify ownership and eligibility, and locate the queued job.
        document_job_pairs: list[tuple[str, str]] = []
        with get_db() as db:
            for document_id in deduped_ids:
                document = db.execute(
                    """
                    SELECT id, status FROM documents
                    WHERE id = ? AND owner_id = ?
                    """,
                    (document_id, owner_id),
                ).fetchone()

                if document is None:
                    raise AppException(
                        404,
                        "DOCUMENT_NOT_FOUND",
                        f"Document {document_id} not found.",
                    )

                if document["status"] != "uploaded":
                    raise AppException(
                        422,
                        "DOCUMENT_NOT_ELIGIBLE",
                        (
                            f"Document {document_id} is not eligible "
                            "for batching."
                        ),
                    )

                job = db.execute(
                    """
                    SELECT id, status, batch_id FROM ingestion_jobs
                    WHERE document_id = ? AND owner_id = ?
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (document_id, owner_id),
                ).fetchone()

                if job is None:
                    raise AppException(
                        409,
                        "INGESTION_JOB_MISSING",
                        (
                            f"Document {document_id} has no queued "
                            "ingestion job."
                        ),
                    )

                if job["batch_id"] is not None:
                    raise AppException(
                        409,
                        "DOCUMENT_ALREADY_BATCHED",
                        (
                            f"Document {document_id} already belongs "
                            "to a batch."
                        ),
                    )

                document_job_pairs.append((document_id, job["id"]))

        compatibility = self._resolve_compatibility()
        generation_id = self._new_generation_id()

        result = self.batch_repo.create_batch_atomic(
            owner_id=owner_id,
            namespace_id=namespace_id,
            generation_id=generation_id,
            compatibility=compatibility,
            document_job_pairs=document_job_pairs,
        )

        if result.status != DocumentWriteStatus.CREATED:
            raise AppException(
                409,
                "BATCH_CREATE_REJECTED",
                f"Batch creation rejected: {result.status}",
            )

        batch = result.data

        try:
            self._provision_generation(
                batch=batch,
                owner_id=owner_id,
                namespace_id=namespace_id,
                generation_id=generation_id,
                compatibility=compatibility,
            )
        except Exception:
            self._release(batch["id"], owner_id, generation_id)
            raise

        queued = self.batch_repo.update_status(
            batch_id=batch["id"],
            owner_id=owner_id,
            expected_status="provisioning",
            new_status="queued",
        )
        if queued.status != DocumentWriteStatus.UPDATED:
            self._release(batch["id"], owner_id, generation_id)
            raise AppException(
                409,
                "BATCH_CREATE_REJECTED",
                f"Batch could not be queued: {queued.status}",
            )
        log_event(
            logger, logging.INFO, "batch.created",
            batch_id=batch["id"], generation_id=generation_id,
            document_count=len(document_job_pairs),
        )

        return self.batch_repo.get_batch(batch["id"], owner_id)

    def _release(self, batch_id: str, owner_id: str, generation_id: str) -> None:
        """Return a batch's jobs to the unbatched queue."""
        generation = self.namespace_repo.get_generation(generation_id)
        if generation is not None and generation["status"] == "building":
            self.namespace_repo.fail_generation(generation_id)
        self.batch_repo.release_unstarted_batch(batch_id, owner_id)

    def admit_queued_jobs(self, namespace_id: str = "default") -> str | None:
        """Batch waiting uploads once the namespace is free."""
        waiting = self.batch_repo.next_admissible_documents(namespace_id)
        if waiting is None:
            return None
        owner_id, document_ids = waiting
        batch = self.create_batch(
            owner_id=owner_id,
            document_ids=document_ids,
            namespace_id=namespace_id,
        )
        return batch["id"]

    def release_stale_provisioning(self, older_than_seconds: int = 300) -> int:
        """Free the namespace after a crash in the middle of provisioning."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=older_than_seconds)
        stale = self.batch_repo.list_stale_provisioning(cutoff.isoformat())
        for batch in stale:
            self._release(batch["id"], batch["owner_id"], batch["generation_id"])
        return len(stale)

    def _provision_generation(
        self,
        *,
        batch: dict[str, Any],
        owner_id: str,
        namespace_id: str,
        generation_id: str,
        compatibility: dict[str, Any],
    ) -> None:
        """Idempotently provision RAG + Backend generations, copy-forward."""
        creation_operation_id = batch["id"]

        # RAG generation (idempotent through creation_operation_id).
        self.generation_repo.create_generation(
            generation_id=generation_id,
            creation_operation_id=creation_operation_id,
            compatibility=compatibility,
        )

        # Backend generation (descriptor mismatch raises InvariantViolation).
        self.namespace_repo.ensure_default_namespace()
        self.namespace_repo.create_generation(
            generation_id=generation_id,
            namespace=namespace_id,
            compatibility=compatibility,
        )

        # Copy-forward from active generation, if one exists.
        active = self.namespace_repo.get_active_generation(namespace_id)
        if active is not None:
            copy_result = self.index_store.copy_generation(
                source_generation_id=active["id"],
                target_generation_id=generation_id,
            )
            if copy_result.conflict_ids:
                raise AppException(
                    409,
                    "COPY_FORWARD_CONFLICT",
                    f"Copy-forward conflicts: {list(copy_result.conflict_ids)}",
                )

    def _resolve_compatibility(self) -> dict[str, Any]:
        from rag.chunking.config import ChunkingConfig
        from rag.chunking.structure_aware import CHUNKER_IMPLEMENTATION_VERSION
        from rag.embedding.config import get_embedding_settings
        from rag.embedding.factory import create_embedding_service

        settings = get_embedding_settings()

        provider = settings.provider
        model = settings.model_name
        dimension = settings.dimension

        if not provider or not provider.strip():
            raise AppException(
                500, "EMBEDDING_CONFIG_INCOMPLETE",
                "EMBEDDING_PROVIDER is not configured.",
            )
        if not model or not model.strip():
            raise AppException(
                500, "EMBEDDING_CONFIG_INCOMPLETE",
                "EMBEDDING_MODEL_NAME is not configured.",
            )

        if dimension is None:
            embedding_service = create_embedding_service()
            probe_response = embedding_service.embed(
                ["probe"], input_type="document"
            )
            provider = probe_response.provider
            model = probe_response.model
            dimension = probe_response.dimension

        if not dimension or dimension <= 0:
            raise AppException(
                500, "EMBEDDING_CONFIG_INCOMPLETE",
                "Embedding dimension could not be determined.",
            )

        chunking = ChunkingConfig()
        return {
            "embedding": {
                "provider": provider,
                "model": model,
                "dimension": dimension,
            },
            "chunking": {
                "implementation_version": CHUNKER_IMPLEMENTATION_VERSION,
                "config": {
                    "max_tokens": chunking.max_tokens,
                    "overlap_tokens": chunking.overlap_tokens,
                    "strategy": chunking.strategy,
                    "encoding_name": chunking.encoding_name,
                },
            },
        }

    @staticmethod
    def _new_generation_id() -> str:
        from uuid import uuid4

        return f"gen-{uuid4().hex}"

    def retry_batch(self, *, batch_id: str, owner_id: str) -> dict[str, Any]:
        result = self.batch_repo.retry_batch_atomic(
            batch_id=batch_id, owner_id=owner_id,
        )
        if result.status == DocumentWriteStatus.JOB_NOT_FOUND:
            raise AppException(404, "BATCH_NOT_FOUND", "Batch not found.")
        if result.status != DocumentWriteStatus.UPDATED:
            raise AppException(
                409, "BATCH_RETRY_REJECTED",
                f"Batch retry rejected: {result.status}",
            )
        return result.data["batch"]