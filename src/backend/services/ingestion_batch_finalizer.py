import logging
from typing import Any

from core.database import get_db
from core.exceptions import AppException
from rag.indexing.generation import (
    GenerationNotFoundError,
    GenerationRepository,
)
from repositories.chunk_repository import ChunkRepository
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    IngestionJobStatus,
)
from repositories.ingestion_batch_repository import (
    IngestionBatchRepository,
)
from repositories.rag_namespace_repository import RagNamespaceRepository
from rag.indexing.store import SQLiteIndexStore

logger = logging.getLogger(__name__)


class IngestionBatchFinalizer:
    """Production finalizer for completed ingestion batches."""

    def __init__(
        self,
        batch_repo: IngestionBatchRepository | None = None,
        namespace_repo: RagNamespaceRepository | None = None,
        chunk_repo: ChunkRepository | None = None,
        index_store: SQLiteIndexStore | None = None,
        generation_repo: GenerationRepository | None = None,
    ) -> None:
        self.batch_repo = batch_repo or IngestionBatchRepository()
        self.namespace_repo = namespace_repo or RagNamespaceRepository()
        self.chunk_repo = chunk_repo or ChunkRepository()
        self.index_store = index_store or SQLiteIndexStore()
        self.generation_repo = generation_repo or GenerationRepository(
            self.index_store.db_path
        )

    def maybe_finalize_batch(
        self,
        *,
        batch_id: str,
        owner_id: str,
    ) -> None:
        """Finalize the batch only when every member job has succeeded."""
        batch = self.batch_repo.get_batch(batch_id, owner_id)
        if batch is None:
            logger.warning(
                "Finalizer: batch %s not found for owner %s",
                batch_id,
                owner_id,
            )
            return

        if batch["status"] == "completed":
            return

        if batch["status"] == "failed":
            return

        members = self.batch_repo.list_member_jobs(batch_id, owner_id)
        if not members:
            self._discard_empty_batch(batch, owner_id)
            return

        for member in members:
            if member.job_status != IngestionJobStatus.SUCCEEDED.value:
                return
            if member.membership_status != "indexed":
                return

        self.finalize_batch(batch_id=batch_id, owner_id=owner_id)

    def _discard_empty_batch(self, batch: dict[str, Any], owner_id: str) -> None:
        """Every document failed: release the namespace."""
        generation = self.namespace_repo.get_generation(batch["generation_id"])
        if generation is not None and generation["status"] == "building":
            self.namespace_repo.fail_generation(batch["generation_id"])
        self.batch_repo.delete_empty_batch(batch["id"], owner_id)

    def finalize_batch(
        self,
        *,
        batch_id: str,
        owner_id: str,
    ) -> None:
        """Run the full finalization sequence, idempotently."""
        batch = self.batch_repo.get_batch(batch_id, owner_id)
        if batch is None:
            return

        if batch["status"] == "completed":
            return

        generation_id = batch["generation_id"]
        namespace_id = batch["namespace_id"]

        members = self.batch_repo.list_member_jobs(batch_id, owner_id)
        for member in members:
            if member.job_status != IngestionJobStatus.SUCCEEDED.value:
                raise AppException(409, "BATCH_NOT_READY", "...")
            if member.membership_status != "indexed":
                raise AppException(409, "BATCH_MEMBERSHIP_NOT_INDEXED", "...")

        # Verify every member's chunks have vectors in the target generation.
        self._verify_member_vectors(
            members=members,
            generation_id=generation_id,
            owner_id=owner_id,
        )

        # Transition to finalizing only from queued/processing/failed.
        if batch["status"] in ("queued", "processing", "failed"):
            result = self.batch_repo.update_status(
                batch_id=batch_id,
                owner_id=owner_id,
                expected_status=batch["status"],
                new_status="finalizing",
            )
            if result.status != DocumentWriteStatus.UPDATED:
                logger.warning(
                    "Finalizer: could not transition batch %s to finalizing",
                    batch_id,
                )
                return
            batch = result.data

        # Drop partial vectors of documents that failed out of this batch.
        for document_id in self.batch_repo.list_failed_document_ids(
            batch_id, owner_id
        ):
            self.index_store.delete_by_document(document_id)

        # Seal RAG generation (idempotent).
        self._seal_rag_generation(generation_id)

        # Verify SEALED status.
        rag_generation = self.generation_repo.get_generation(generation_id)
        if rag_generation is None:
            raise AppException(
                500,
                "RAG_GENERATION_MISSING",
                "RAG generation missing during finalization.",
            )
        if rag_generation["status"] != "SEALED":
            raise AppException(
                500,
                "RAG_GENERATION_NOT_SEALED",
                "RAG generation is not sealed after seal call.",
            )

        # Backend generation lifecycle: building -> validating -> ready.
        backend_generation = self.namespace_repo.get_generation(
            generation_id
        )
        if backend_generation is None:
            raise AppException(
                500,
                "BACKEND_GENERATION_MISSING",
                "Backend generation missing during finalization.",
            )

        if backend_generation["status"] == "building":
            self.namespace_repo.mark_generation_validating(generation_id)
            backend_generation = self.namespace_repo.get_generation(
                generation_id
            )

        if backend_generation["status"] == "validating":
            self.namespace_repo.mark_generation_ready(generation_id)
            backend_generation = self.namespace_repo.get_generation(
                generation_id
            )

        if backend_generation["status"] == "ready":
            self.namespace_repo.activate_generation(
                generation_id, namespace=namespace_id
            )
            backend_generation = self.namespace_repo.get_generation(generation_id)
            if backend_generation is None or backend_generation["status"] != "active":
                raise AppException(500, "ACTIVATION_FAILED", "...")

        active_after = self.namespace_repo.get_active_generation(namespace_id)
        if active_after is None or active_after["id"] != generation_id:
            raise AppException(500, "ACTIVATION_NOT_CONFIRMED", "...")

        result = self.batch_repo.update_status(
            batch_id=batch_id, owner_id=owner_id,
            expected_status="finalizing", new_status="completed",
            completed_at=self._now(),
        )
        if result.status != DocumentWriteStatus.UPDATED:
            raise AppException(500, "BATCH_COMPLETION_NOT_CONFIRMED", "...")

        # Mark batch completed only after activation.
        self.batch_repo.update_status(
            batch_id=batch_id,
            owner_id=owner_id,
            expected_status="finalizing",
            new_status="completed",
            completed_at=self._now(),
        )

    def _seal_rag_generation(self, generation_id: str) -> None:
        """Seal RAG generation idempotently."""
        try:
            existing = self.generation_repo.get_generation(generation_id)
            if existing is None:
                raise GenerationNotFoundError(
                    f"generation not found: {generation_id}"
                )
            if existing["status"] == "SEALED":
                return
            self.generation_repo.seal_generation(generation_id)
        except GenerationNotFoundError:
            raise

    def _verify_member_vectors(
        self,
        *,
        members: list,
        generation_id: str,
        owner_id: str,
    ) -> None:
        """Verify every member's chunks exist in the target generation."""
        for member in members:
            backend_chunks = self.chunk_repo.get_by_document(
                member.document_id, owner_id
            )
            for chunk in backend_chunks:
                indexed = self.index_store.get(generation_id, chunk["id"])
                if indexed is None:
                    raise AppException(
                        409,
                        "BATCH_VECTOR_MISSING",
                        (
                            f"Chunk {chunk['id']} is missing from "
                            f"generation {generation_id}."
                        ),
                    )

    @staticmethod
    def _now() -> str:
        from datetime import datetime, timezone

        return datetime.now(timezone.utc).isoformat()