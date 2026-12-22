
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Generic, TypeVar


T = TypeVar("T")


class DocumentWriteStatus(str, Enum):
    CREATED = "created"
    UPDATED = "updated"
    VALIDATED = "validated"
    DOCUMENT_NOT_FOUND = "document_not_found"
    DOCUMENT_LOCKED = "document_locked"
    INVALID_INPUT = "invalid_input"
    INVALID_TRANSITION = "invalid_transition"
    JOB_NOT_FOUND = "job_not_found"
    USER_DOCUMENTS_LOCKED = "user_documents_locked"
    ALREADY_COMPLETED = "already_completed"

class RepositoryReason(str, Enum):
    CLAIM_EXPIRED = "claim_expired"
    CLAIM_MISMATCH = "claim_mismatch"
    CHECKPOINT_CONFLICT = "checkpoint_conflict"
    INVALID_STATE = "invalid_state"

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
    reason: RepositoryReason | None = None


INGESTION_JOB_TRANSITIONS = frozenset({
    (
        IngestionJobStatus.QUEUED.value,
        IngestionJobStatus.RUNNING.value,
    ),
    (
        IngestionJobStatus.RUNNING.value,
        IngestionJobStatus.SUCCEEDED.value,
    ),
    (
        IngestionJobStatus.RUNNING.value,
        IngestionJobStatus.FAILED.value,
    ),
})

INGESTION_JOB_CLAIM_TRANSITIONS = frozenset({
    (
        IngestionJobStatus.QUEUED.value,
        IngestionJobStatus.RUNNING.value,
    ),
})


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


def resolve_now(now: str | None = None) -> str:
    """Use the supplied timestamp or generate one in UTC."""
    return now if now is not None else utc_now_iso()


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


def check_document_lock(
    db: sqlite3.Connection,
    document_id: str,
    owner_id: str,
    now: str,
) -> DocumentWriteStatus | None:
    """
    Check document locks without requiring the document row to exist.

    Expired confirmation locks are cleaned up. Execution locks remain
    active regardless of elapsed time.
    """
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


def check_user_document_gate(
    db: sqlite3.Connection,
    owner_id: str,
) -> dict | None:
    """Return the active user-level Documents gate, if present."""
    row = db.execute(
        """
        SELECT owner_id, operation_id, state
        FROM user_document_gates
        WHERE owner_id = ?
        """,
        (owner_id,),
    ).fetchone()

    return dict(row) if row else None


def check_admitted_job_access(
    db: sqlite3.Connection,
    owner_id: str,
    document_id: str,
    job_id: str,
    allowed_statuses: tuple[str, ...],
) -> DocumentWriteStatus | None:
    """
    Authorize a pre-admitted ingestion job while the owner gate is draining.

    When no owner gate exists, the caller retains the existing document-lock
    validation path.
    """
    gate = check_user_document_gate(db, owner_id)

    if gate is None:
        return None

    if gate["state"] == "fenced":
        return DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    placeholders = ",".join("?" for _ in allowed_statuses)

    job = db.execute(
        f"""
        SELECT id
        FROM ingestion_jobs
        WHERE id = ?
          AND owner_id = ?
          AND document_id = ?
          AND admitted_operation_id = ?
          AND status IN ({placeholders})
        """,
        (
            job_id,
            owner_id,
            document_id,
            gate["operation_id"],
            *allowed_statuses,
        ),
    ).fetchone()

    if job is None:
        return DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    return None


def check_ingestion_claim_access_with_reason(
    db: sqlite3.Connection,
    job_id: str,
    owner_id: str,
    claim_generation: int,
    claim_id: str,
    now: str,
) -> tuple[DocumentWriteStatus | None, RepositoryReason | None]:
    """Validate claim identity and strict lease expiration with a reason."""
    row = db.execute(
        """
        SELECT claim_generation, claim_id, lease_expires_at
        FROM ingestion_jobs
        WHERE id = ? AND owner_id = ?
        """,
        (job_id, owner_id),
    ).fetchone()

    if row is None:
        return DocumentWriteStatus.JOB_NOT_FOUND, None

    if (
        row["claim_id"] is None
        or row["claim_id"] != claim_id
        or row["claim_generation"] != claim_generation
    ):
        return (
            DocumentWriteStatus.INVALID_TRANSITION,
            RepositoryReason.CLAIM_MISMATCH,
        )

    if row["lease_expires_at"] is None:
        return (
            DocumentWriteStatus.INVALID_TRANSITION,
            RepositoryReason.CLAIM_MISMATCH,
        )

    if row["lease_expires_at"] <= now:
        return (
            DocumentWriteStatus.INVALID_TRANSITION,
            RepositoryReason.CLAIM_EXPIRED,
        )

    return None, None


def check_ingestion_claim_access(
    db: sqlite3.Connection,
    job_id: str,
    owner_id: str,
    claim_generation: int,
    claim_id: str,
    now: str,
) -> DocumentWriteStatus | None:
    """Backward-compatible status-only claim validation."""
    status, _ = check_ingestion_claim_access_with_reason(
        db=db,
        job_id=job_id,
        owner_id=owner_id,
        claim_generation=claim_generation,
        claim_id=claim_id,
        now=now,
    )
    return status