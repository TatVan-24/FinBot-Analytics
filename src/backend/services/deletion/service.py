from datetime import datetime, timedelta, timezone
from uuid import uuid4

from core.exceptions import AppException
from repositories.deletion_operation_repository import DeletionOperationRepository
from repositories.document_lock_repository import DocumentLockRepository
from repositories.document_repository import DocumentRepository
from services.deletion.purge_service import (
    DeletionNotReadyError,
    PurgeService,
)


class DeletionService:
    CONFIRMATION_TTL_SECONDS = 60

    def __init__(
        self,
        *,
        documents: DocumentRepository | None = None,
        locks: DocumentLockRepository | None = None,
        operations: DeletionOperationRepository | None = None,
        purge: PurgeService | None = None,
    ):
        self.documents = documents or DocumentRepository()
        self.locks = locks or DocumentLockRepository()
        self.operations = operations or DeletionOperationRepository()
        self.purge = purge or PurgeService(
            documents=self.documents,
            operations=self.operations,
        )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def request_confirmation(self, document_id: str, owner_id: str) -> dict:
        document = self.documents.get_by_id(document_id, owner_id)
        if document is None:
            raise AppException(404, "DOCUMENT_NOT_FOUND", "Document not found.")

        now = self._now()
        now_iso = now.isoformat()
        expires_at = (now + timedelta(seconds=self.CONFIRMATION_TTL_SECONDS)).isoformat()
        lock_token = str(uuid4())
        lock = self.locks.acquire_confirmation_lock(
            document_id=document_id,
            owner_id=owner_id,
            lock_token=lock_token,
            now=now_iso,
            expires_at=expires_at,
        )
        if lock is None:
            raise AppException(
                409,
                "DOCUMENT_LOCKED",
                "Document is already being modified or deleted.",
            )
        return {
            "document_id": document_id,
            "lock_token": lock_token,
            "expires_at": expires_at,
        }

    def cancel_confirmation(
        self, document_id: str, owner_id: str, lock_token: str
    ) -> dict:
        released = self.locks.release_confirmation_lock(document_id, owner_id, lock_token)
        return {"document_id": document_id, "released": released}

    def confirm_and_execute(
        self, document_id: str, owner_id: str, lock_token: str
    ) -> dict:
        now = self._now().isoformat()
        operation_id = str(uuid4())
        operation = self.operations.create_and_promote_lock(
            operation_id=operation_id,
            document_id=document_id,
            owner_id=owner_id,
            lock_token=lock_token,
            now=now,
        )
        if operation is None:
            raise AppException(
                409,
                "CONFIRMATION_EXPIRED_OR_INVALID",
                "Deletion confirmation expired or is no longer valid.",
            )

        gate = self.operations.get_gate(owner_id, operation_id)
        if gate and gate["state"] == "draining":
            return {
                "operation_id": operation_id,
                "document_id": document_id,
                "status": "pending",
                "message": "Waiting for admitted ingestion jobs to finish.",
            }

        try:
            result = self.purge.execute(operation_id, owner_id)
            return {
                "operation_id": operation_id,
                "document_id": document_id,
                **result.__dict__,
            }
        except DeletionNotReadyError as exc:
            raise AppException(
                409,
                "DELETION_NOT_READY",
                str(exc),
                {"operation_id": operation_id},
            ) from exc
        except Exception as exc:
            raise AppException(
                500,
                "DELETION_FAILED",
                "Deletion failed. The source was retained unless archive verification had succeeded.",
                {"operation_id": operation_id, "reason": str(exc)},
            ) from exc

    def list_operations(self, owner_id: str) -> list[dict]:
        return self.operations.list_by_owner(owner_id)

    def get_operation(self, operation_id: str, owner_id: str) -> dict:
        operation = self.operations.get_by_id(operation_id, owner_id)
        if operation is None:
            raise AppException(404, "DELETION_OPERATION_NOT_FOUND", "Deletion operation not found.")
        return operation

    def retry(self, operation_id: str, owner_id: str) -> dict:
        operation = self.get_operation(operation_id, owner_id)
        if operation["status"] == "completed":
            return {"operation_id": operation_id, "status": "completed"}

        try:
            result = self.purge.execute(operation_id, owner_id)
            return {"operation_id": operation_id, **result.__dict__}
        except DeletionNotReadyError as exc:
            raise AppException(
                409,
                "DELETION_NOT_READY",
                str(exc),
                {"operation_id": operation_id},
            ) from exc
        except Exception as exc:
            raise AppException(
                500,
                "DELETION_FAILED",
                "Deletion retry failed. The operation remains recoverable.",
                {"operation_id": operation_id, "reason": str(exc)},
            ) from exc
