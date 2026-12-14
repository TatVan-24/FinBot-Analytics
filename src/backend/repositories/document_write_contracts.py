import sqlite3
from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar


T = TypeVar("T")


class DocumentWriteStatus(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    DOCUMENT_NOT_FOUND = "document_not_found"
    DOCUMENT_LOCKED = "document_locked"
    INVALID_INPUT = "invalid_input"
    JOB_NOT_FOUND = "job_not_found"


class DocumentLockPurpose(str, Enum):
    CONFIRMATION = "confirmation"
    EXECUTION = "execution"


class IngestionJobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class RepositoryResult(Generic[T]):
    status: DocumentWriteStatus
    data: T | None = None


INGESTION_JOB_CLAIM_TRANSITIONS = frozenset({
    (
        IngestionJobStatus.QUEUED.value,
        IngestionJobStatus.RUNNING.value,
    ),
})


def check_document_write_access(
    db: sqlite3.Connection,
    document_id: str,
    owner_id: str,
    now: str,
) -> DocumentWriteStatus | None:
    document = db.execute(
        """
        SELECT id
        FROM documents
        WHERE id = ? AND owner_id = ?
        """,
        (document_id, owner_id),
    ).fetchone()

    if document is None:
        return DocumentWriteStatus.DOCUMENT_NOT_FOUND

    db.execute(
        """
        DELETE FROM document_locks
        WHERE document_id = ?
          AND owner_id = ?
          AND purpose = ?
          AND expires_at <= ?
        """,
        (
            document_id,
            owner_id,
            DocumentLockPurpose.CONFIRMATION.value,
            now,
        ),
    )

    active_lock = db.execute(
        """
        SELECT 1
        FROM document_locks
        WHERE document_id = ?
          AND owner_id = ?
        """,
        (document_id, owner_id),
    ).fetchone()

    if active_lock is not None:
        return DocumentWriteStatus.DOCUMENT_LOCKED

    return None