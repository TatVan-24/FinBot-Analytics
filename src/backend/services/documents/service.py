
import logging
from datetime import datetime, timezone
from pathlib import PurePath
from uuid import uuid4

from core.database import get_db
from core.exceptions import AppException
from observability import log_event
from repositories.document_repository import DocumentRepository
from storage.local_file_storage import LocalFileStorage
from repositories.document_ingestion_repository import (
    DocumentIngestionRepository,
)
from repositories.document_write_contracts import DocumentWriteStatus
from core.config import get_settings
from core.transaction import (
    TransactionConnectionCloseError,
    TransactionOutcomeUnknownError,
)

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {"txt", "md", "pdf"}

DOCUMENT_STATUSES = {
    "uploaded",
    "processing",
    "ready",
    "failed",
}

class DocumentService:
    def __init__(
        self,
        repository: DocumentRepository | None = None,
        storage: LocalFileStorage | None = None,
        ingestion_repository: DocumentIngestionRepository | None = None,
    ):
        self.repository = repository or DocumentRepository()
        self.storage = storage or LocalFileStorage()
        self.ingestion_repository = (
            ingestion_repository or DocumentIngestionRepository()
        )

    def upload_document(
        self,
        owner_id: str,
        filename: str,
        content: bytes,
        content_type: str | None = None,
    ):
        if not filename or not filename.strip():
            raise AppException(
                status_code=422,
                code="INVALID_FILENAME",
                message="Filename is required.",
            )

        safe_filename = PurePath(filename.replace("\\", "/")).name
        extension = safe_filename.rsplit(".", 1)[-1].lower() if "." in safe_filename else ""

        if extension not in SUPPORTED_EXTENSIONS:
            raise AppException(
                status_code=422,
                code="UNSUPPORTED_FILE_TYPE",
                message="Unsupported document file type.",
            )

        if not content:
            raise AppException(
                status_code=422,
                code="EMPTY_FILE",
                message="Uploaded file is empty.",
            )

        max_file_size_bytes = get_settings().max_upload_size_bytes

        if len(content) > max_file_size_bytes:
            limit_mb = max_file_size_bytes / (1024 * 1024)
            raise AppException(
                status_code=413,
                code="FILE_TOO_LARGE",
                message=f"File size exceeds the {limit_mb:g} MB limit.",
            )

        if extension == "pdf":
            if b"%PDF-" not in content[:1024]:
                raise AppException(
                    status_code=422,
                    code="INVALID_PDF",
                    message="File is not a valid PDF.",
                )
            content_type = "application/pdf"

        document_id = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()

        storage_key = self.storage.save(content, extension)

        document = {
            "id": document_id,
            "owner_id": owner_id,
            "filename": safe_filename,
            "file_extension": extension,
            "content_type": content_type or "application/octet-stream",
            "size_bytes": len(content),
            "storage_key": storage_key,
            "status": "uploaded",
            "created_at": now,
            "updated_at": now,
        }

        job = {
            "id": str(uuid4()),
            "owner_id": owner_id,
            "document_id": document_id,
            "job_type": "KNOWLEDGE_INDEXING",
            "status": "queued",
            "attempt": 0,
            "error_message": None,
            "started_at": None,
            "completed_at": None,
            "created_at": now,
            "updated_at": now,
            "admitted_operation_id": None,
        }

        try:
            result = self.ingestion_repository.create_document_and_job(
                document=document,
                job=job,
                now=now,
            )

            if result.status == DocumentWriteStatus.CREATED:
                log_event(
                    logger, logging.INFO, "document.uploaded",
                    document_id=document_id, job_id=job["id"],
                    file_extension=document["file_extension"],
                    size_bytes=document["size_bytes"],
                )
                return result.data

            error_mapping = {
                DocumentWriteStatus.USER_DOCUMENTS_LOCKED: (
                    409, "USER_DOCUMENTS_LOCKED",
                    "Document uploads are temporarily blocked."
                ),
                DocumentWriteStatus.DOCUMENT_LOCKED: (
                    409, "DOCUMENT_LOCKED",
                    "Document is currently locked."
                ),
                DocumentWriteStatus.DOCUMENT_NOT_FOUND: (
                    404, "DOCUMENT_NOT_FOUND",
                    "Document not found."
                ),
            }

            status_code, code, message = error_mapping.get(
                result.status,
                (500, "DOCUMENT_INGESTION_CREATE_FAILED",
                 "Could not create document and ingestion job.")
            )

            raise AppException(status_code, code, message)

        except (
            TransactionOutcomeUnknownError,
            TransactionConnectionCloseError,
        ):
            # DB outcome is uncertain, or commit succeeded.
            # Preserve the file to avoid a dangling database record.
            raise

        except Exception:
            # The transaction did not commit, or the workflow was rejected.
            self.storage.delete(storage_key)
            raise

    def list_documents(
        self,
        owner_id: str,
        search: str | None = None,
        file_extension: str | None = None,
        status: str | None = None,
    ):
        if file_extension:
            file_extension = file_extension.lower().lstrip(".")

            if file_extension not in SUPPORTED_EXTENSIONS:
                raise AppException(
                    status_code=422,
                    code="UNSUPPORTED_FILE_TYPE",
                    message="Unsupported document file type.",
                )

        if status and status not in DOCUMENT_STATUSES:
            raise AppException(
                status_code=422,
                code="INVALID_DOCUMENT_STATUS",
                message="Invalid document status.",
            )

        documents = self.repository.list(
            owner_id=owner_id,
            search=search,
            file_extension=file_extension,
            status=status,
        )
        return [
            self._with_failure_reason(document, owner_id)
            for document in documents
        ]

    def get_document(self, document_id: str, owner_id: str):
        document = self.repository.get_by_id(
            document_id=document_id,
            owner_id=owner_id,
        )

        if document is None:
            raise AppException(
                status_code=404,
                code="DOCUMENT_NOT_FOUND",
                message="Document not found.",
            )

        return self._with_failure_reason(document, owner_id)

    def _with_failure_reason(self, document, owner_id: str):
        """A failed file has left its batch, so report the reason here."""
        if dict(document).get("status") != "failed":
            return document
        with get_db() as db:
            job = db.execute(
                "SELECT error_message FROM ingestion_jobs "
                "WHERE document_id = ? AND owner_id = ? "
                "ORDER BY created_at DESC LIMIT 1",
                (document["id"], owner_id),
            ).fetchone()
        return {
            **dict(document),
            "failure_reason": job["error_message"] if job else None,
        }

    def delete_document(self, document_id: str, owner_id: str):
        """Legacy direct deletion is intentionally disabled to prevent purge bypass."""
        self.get_document(document_id, owner_id)
        raise AppException(
            status_code=409,
            code="DELETION_CONFIRMATION_REQUIRED",
            message="Use the deletion confirmation workflow.",
        )
