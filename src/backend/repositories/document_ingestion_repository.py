
from typing import Any

from repositories.document_write_contracts import (
    DocumentWriteStatus,
    IngestionJobStatus,
    RepositoryResult,
    check_document_lock,
    check_user_document_gate,
    resolve_now,
)
from core.transaction import TransactionCoordinator

class DocumentIngestionRepository:
    """Atomically create document metadata and its ingestion job."""

    def __init__(
        self,
        transaction_coordinator: TransactionCoordinator | None = None,
    ):
        self.transaction_coordinator = (
            transaction_coordinator or TransactionCoordinator()
        )
    def create_document_and_job(
        self,
        document: dict[str, Any],
        job: dict[str, Any],
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        required_document_fields = {
            "id", "owner_id", "filename", "file_extension",
            "content_type", "size_bytes", "storage_key",
            "status", "created_at", "updated_at",
        }
        required_job_fields = {
            "id", "owner_id", "document_id", "job_type", "status",
            "attempt", "error_message", "started_at", "completed_at",
            "created_at", "updated_at", "admitted_operation_id",
        }

        if not required_document_fields.issubset(document):
            return RepositoryResult(DocumentWriteStatus.INVALID_INPUT)

        if not required_job_fields.issubset(job):
            return RepositoryResult(DocumentWriteStatus.INVALID_INPUT)

        if job["status"].lower() != IngestionJobStatus.QUEUED.value:
            return RepositoryResult(DocumentWriteStatus.INVALID_INPUT)

        if (
            document["id"] != job["document_id"]
            or document["owner_id"] != job["owner_id"]
        ):
            return RepositoryResult(DocumentWriteStatus.INVALID_INPUT)

        timestamp = resolve_now(now)

        with self.transaction_coordinator.transaction() as db:

            # Reject new uploads while the owner's Documents gate is active.
            if check_user_document_gate(db, document["owner_id"]) is not None:
                return RepositoryResult(
                    DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                )

            # Check locks before inserting either row.
            blocked = check_document_lock(
                db=db,
                document_id=document["id"],
                owner_id=document["owner_id"],
                now=timestamp,
            )
            if blocked is not None:
                return RepositoryResult(blocked)

            db.execute(
                """
                INSERT INTO documents (
                    id, owner_id, filename, file_extension,
                    content_type, size_bytes, storage_key,
                    status, created_at, updated_at
                )
                VALUES (
                    :id, :owner_id, :filename, :file_extension,
                    :content_type, :size_bytes, :storage_key,
                    :status, :created_at, :updated_at
                )
                """,
                document,
            )

            db.execute(
                """
                INSERT INTO ingestion_jobs (
                    id, owner_id, document_id, job_type, status,
                    attempt, error_message, started_at, completed_at,
                    created_at, updated_at, admitted_operation_id
                )
                VALUES (
                    :id, :owner_id, :document_id, :job_type, :status,
                    :attempt, :error_message, :started_at, :completed_at,
                    :created_at, :updated_at, :admitted_operation_id
                )
                """,
                job,
            )

            row = db.execute(
                """
                SELECT *
                FROM documents
                WHERE id = ? AND owner_id = ?
                """,
                (document["id"], document["owner_id"]),
            ).fetchone()

            return RepositoryResult(
                status=DocumentWriteStatus.CREATED,
                data=dict(row),
            )
