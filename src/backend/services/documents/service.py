
from datetime import datetime, timezone
from pathlib import PurePath
from uuid import uuid4

from core.exceptions import AppException
from repositories.document_repository import DocumentRepository
from storage.local_file_storage import LocalFileStorage


SUPPORTED_EXTENSIONS = {"pdf", "txt", "md", "csv"}

DOCUMENT_STATUSES = {
    "uploaded",
    "processing",
    "ready",
    "failed",
}

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024


class DocumentService:
    def __init__(
        self,
        repository: DocumentRepository | None = None,
        storage: LocalFileStorage | None = None,
    ):
        self.repository = repository or DocumentRepository()
        self.storage = storage or LocalFileStorage()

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

        if len(content) > MAX_FILE_SIZE_BYTES:
            raise AppException(
                status_code=413,
                code="FILE_TOO_LARGE",
                message="File size exceeds the 10 MB limit.",
            )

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

        try:
            return self.repository.create(document)
        except Exception:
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

        return self.repository.list(
            owner_id=owner_id,
            search=search,
            file_extension=file_extension,
            status=status,
        )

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

        return document

    def delete_document(self, document_id: str, owner_id: str):
        document = self.get_document(document_id, owner_id)

        deleted = self.repository.delete(
            document_id=document_id,
            owner_id=owner_id,
        )

        if not deleted:
            raise AppException(
                status_code=404,
                code="DOCUMENT_NOT_FOUND",
                message="Document not found.",
            )

        self.storage.delete(document["storage_key"])

        return {"id": document_id, "deleted": True}
