
import pytest

import core.database as database
from core.database import get_db, init_db
from repositories.message_repository import (
    MessageRepository,
    MessageWriteStatus,
)


NOW = "2026-12-14T08:00:00+00:00"
EXPIRED_AT = "2026-12-14T07:59:00+00:00"
FUTURE_EXPIRY = "2026-12-14T08:01:00+00:00"


@pytest.fixture
def repository(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "message-repository-test.db",
    )
    init_db()

    with get_db() as db:
        db.execute(
            """
            INSERT INTO conversations (
                id, owner_id, title, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            ("conv-1", "user-1", "Research", NOW, NOW),
        )

        db.execute(
            """
            INSERT INTO context_segments (
                id, conversation_id, sequence_number,
                title, status, started_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("segment-1", "conv-1", 1, "Initial", "active", NOW),
        )

        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension,
                content_type, size_bytes, storage_key,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "doc-1",
                "user-1",
                "report.txt",
                ".txt",
                "text/plain",
                100,
                "storage/doc-1",
                "ready",
                NOW,
                NOW,
            ),
        )

    return MessageRepository()


def make_message(attachments=None):
    import json

    return {
        "id": "msg-1",
        "conversation_id": "conv-1",
        "role": "user",
        "content": "Analyze this document",
        "attachments": json.dumps(attachments or []),
        "created_at": NOW,
        "metadata": "{}",
    }


def write_message(repository, attachments=None):
    return repository.create_in_active_segment(
        message=make_message(attachments),
        owner_id="user-1",
        attachment_document_ids=attachments or [],
        now=NOW,
    )


def insert_lock(
    document_id="doc-1",
    owner_id="user-1",
    purpose="confirmation",
    expires_at=FUTURE_EXPIRY,
    operation_id=None,
):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO document_locks (
                document_id,
                owner_id,
                lock_token,
                purpose,
                expires_at,
                operation_id,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document_id,
                owner_id,
                f"token-{document_id}",
                purpose,
                expires_at,
                operation_id,
                NOW,
            ),
        )


def test_create_message_without_attachments(repository):
    result = write_message(repository)

    assert result.status == MessageWriteStatus.CREATED
    assert result.message["segment_id"] == "segment-1"


def test_create_message_with_valid_document(repository):
    result = write_message(repository, ["doc-1"])

    assert result.status == MessageWriteStatus.CREATED
    assert result.message["attachments"] == '["doc-1"]'

def test_create_message_rejects_missing_document(repository):
    result = repository.create_in_active_segment(
        message=make_message(["missing-doc"]),
        owner_id="user-1",
        attachment_document_ids=["missing-doc"],
        now=NOW,
    )

    assert result.status == MessageWriteStatus.DOCUMENT_NOT_FOUND


def test_create_message_rejects_foreign_document(repository):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension, content_type,
                size_bytes, storage_key, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "foreign-doc",
                "another-user",
                "report.txt",
                ".txt",
                "text/plain",
                100,
                "storage/foreign-doc",
                "ready",
                NOW,
                NOW,
            ),
        )

    result = repository.create_in_active_segment(
        message=make_message(["foreign-doc"]),
        owner_id="user-1",
        attachment_document_ids=["foreign-doc"],
        now=NOW,
    )

    assert result.status == MessageWriteStatus.DOCUMENT_NOT_FOUND


def test_unexpired_confirmation_lock_blocks_message(repository):
    insert_lock(
        purpose="confirmation",
        expires_at=FUTURE_EXPIRY,
    )

    result = write_message(repository, ["doc-1"])

    assert result.status == MessageWriteStatus.DOCUMENT_LOCKED

    with get_db() as db:
        count = db.execute(
            "SELECT COUNT(*) AS total FROM messages"
        ).fetchone()["total"]

    assert count == 0


def test_execution_lock_blocks_message(repository):
    insert_lock(
        purpose="execution",
        expires_at=None,
        operation_id="operation-1",
    )

    result = write_message(repository, ["doc-1"])

    assert result.status == MessageWriteStatus.DOCUMENT_LOCKED

    with get_db() as db:
        lock = db.execute(
            "SELECT * FROM document_locks WHERE document_id = ?",
            ("doc-1",),
        ).fetchone()

    assert lock is not None
    assert lock["purpose"] == "execution"


def test_expired_confirmation_lock_is_removed_and_message_created(
    repository,
):
    insert_lock(
        purpose="confirmation",
        expires_at=EXPIRED_AT,
    )

    result = write_message(repository, ["doc-1"])

    assert result.status == MessageWriteStatus.CREATED

    with get_db() as db:
        lock = db.execute(
            "SELECT 1 FROM document_locks WHERE document_id = ?",
            ("doc-1",),
        ).fetchone()

        message = db.execute(
            "SELECT * FROM messages WHERE id = ?",
            ("msg-1",),
        ).fetchone()

    assert lock is None
    assert message is not None


def test_missing_active_context_does_not_create_message(repository):
    with get_db() as db:
        db.execute(
            """
            UPDATE context_segments
            SET status = 'closed'
            WHERE conversation_id = ?
            """,
            ("conv-1",),
        )

    result = write_message(repository)

    assert result.status == MessageWriteStatus.ACTIVE_CONTEXT_NOT_FOUND

    with get_db() as db:
        count = db.execute(
            "SELECT COUNT(*) AS total FROM messages"
        ).fetchone()["total"]

    assert count == 0


def test_wrong_conversation_owner_is_rejected(repository):
    result = repository.create_in_active_segment(
        message=make_message(),
        owner_id="another-user",
        attachment_document_ids=[],
        now=NOW,
    )

    assert result.status == MessageWriteStatus.CONVERSATION_NOT_FOUND

    with get_db() as db:
        count = db.execute(
            "SELECT COUNT(*) AS total FROM messages"
        ).fetchone()["total"]

    assert count == 0


def insert_ingestion_job(
    job_id="job-1",
    owner_id="user-1",
    document_id="doc-1",
    status="queued",
):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO ingestion_jobs (
                id, owner_id, document_id, job_type,
                status, attempt, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                owner_id,
                document_id,
                "document_ingestion",
                status,
                0,
                NOW,
                NOW,
            ),
        )


def test_active_ingestion_job_blocks_message(repository):
    insert_ingestion_job()

    result = write_message(repository)

    assert result.status == MessageWriteStatus.PROCESSING_GATE_CLOSED

    with get_db() as db:
        count = db.execute(
            "SELECT COUNT(*) AS total FROM messages"
        ).fetchone()["total"]

    assert count == 0


def test_running_ingestion_job_blocks_message(repository):
    insert_ingestion_job(status="running")

    result = write_message(repository)

    assert result.status == MessageWriteStatus.PROCESSING_GATE_CLOSED


def test_terminal_ingestion_job_does_not_block_message(repository):
    insert_ingestion_job(status="failed")

    result = write_message(repository)

    assert result.status == MessageWriteStatus.CREATED


def test_processing_gate_is_owner_scoped(repository):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension,
                content_type, size_bytes, storage_key,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "doc-2",
                "user-2",
                "other.txt",
                ".txt",
                "text/plain",
                100,
                "storage/doc-2",
                "ready",
                NOW,
                NOW,
            ),
        )

    insert_ingestion_job(
        owner_id="user-2",
        document_id="doc-2",
    )

    state = repository.get_processing_gate_status("user-1")

    assert state == {
        "is_locked": False,
        "active_job_count": 0,
    }


def test_processing_gate_counts_all_active_jobs(repository):
    insert_ingestion_job(job_id="job-1", status="queued")
    insert_ingestion_job(job_id="job-2", status="running")

    state = repository.get_processing_gate_status("user-1")

    assert state == {
        "is_locked": True,
        "active_job_count": 2,
    }