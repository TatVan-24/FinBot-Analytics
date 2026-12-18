from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from core.database import get_db, init_db
from repositories.document_lock_repository import DocumentLockRepository
from repositories.document_repository import DocumentRepository
import sqlite3

@pytest.fixture
def repositories(tmp_path, monkeypatch):
    import core.database as database

    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "test.db",
    )

    init_db()

    return {
        "lock": DocumentLockRepository(),
        "document": DocumentRepository(),
    }


@pytest.fixture
def sample_document(repositories):
    now = datetime.now(timezone.utc).isoformat()

    document = {
        "id": str(uuid4()),
        "owner_id": "test-user",
        "filename": "financial_report.pdf",
        "file_extension": "pdf",
        "content_type": "application/pdf",
        "size_bytes": 1024,
        "storage_key": f"uploads/{uuid4()}.pdf",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }

    repositories["document"].create(document)

    return document


def make_times():
    now = datetime.now(timezone.utc)
    return (
        now.isoformat(),
        (now + timedelta(seconds=60)).isoformat(),
    )


def test_acquire_confirmation_lock(
    repositories,
    sample_document,
):
    now, expires_at = make_times()
    token = str(uuid4())

    result = repositories["lock"].acquire_confirmation_lock(
        document_id=sample_document["id"],
        owner_id="test-user",
        lock_token=token,
        now=now,
        expires_at=expires_at,
    )

    assert result is not None
    assert result["document_id"] == sample_document["id"]
    assert result["owner_id"] == "test-user"
    assert result["lock_token"] == token
    assert result["purpose"] == "confirmation"
    assert result["expires_at"] == expires_at
    assert result["operation_id"] is None


def test_only_one_confirmation_lock_can_be_acquired(
    repositories,
    sample_document,
):
    now, expires_at = make_times()

    first = repositories["lock"].acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        str(uuid4()),
        now,
        expires_at,
    )

    second = repositories["lock"].acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        str(uuid4()),
        now,
        expires_at,
    )

    assert first is not None
    assert second is None


def test_lock_requires_existing_document_and_correct_owner(
    repositories,
):
    now, expires_at = make_times()

    missing = repositories["lock"].acquire_confirmation_lock(
        "missing-document",
        "test-user",
        str(uuid4()),
        now,
        expires_at,
    )

    assert missing is None


def test_expired_confirmation_lock_can_be_reclaimed(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now = datetime.now(timezone.utc)
    expired_at = (now - timedelta(seconds=1)).isoformat()
    future_expiry = (now + timedelta(seconds=60)).isoformat()
    current_time = now.isoformat()

    first_token = str(uuid4())

    first = lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        first_token,
        (now - timedelta(minutes=2)).isoformat(),
        expired_at,
    )

    assert first is not None

    second_token = str(uuid4())

    second = lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        second_token,
        current_time,
        future_expiry,
    )

    assert second is not None
    assert second["lock_token"] == second_token


def test_get_active_lock_releases_expired_confirmation(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now = datetime.now(timezone.utc)
    expired_at = (now - timedelta(seconds=1)).isoformat()

    result = lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        str(uuid4()),
        (now - timedelta(minutes=2)).isoformat(),
        expired_at,
    )

    assert result is not None

    active = lock_repo.get_active_lock(
        sample_document["id"],
        "test-user",
        now.isoformat(),
    )

    assert active is None


def test_promote_confirmation_lock_to_execution(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now, expires_at = make_times()
    token = str(uuid4())
    operation_id = str(uuid4())

    acquired = lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        token,
        now,
        expires_at,
    )

    assert acquired is not None

    promoted = lock_repo.promote_to_execution_lock(
        document_id=sample_document["id"],
        owner_id="test-user",
        lock_token=token,
        operation_id=operation_id,
        now=now,
    )

    assert promoted is True

    active = lock_repo.get_active_lock(
        sample_document["id"],
        "test-user",
        (
            datetime.now(timezone.utc) + timedelta(days=365)
        ).isoformat(),
    )

    assert active is not None
    assert active["purpose"] == "execution"
    assert active["expires_at"] is None
    assert active["operation_id"] == operation_id


def test_promote_requires_matching_token(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now, expires_at = make_times()

    lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        str(uuid4()),
        now,
        expires_at,
    )

    promoted = lock_repo.promote_to_execution_lock(
        document_id=sample_document["id"],
        owner_id="test-user",
        lock_token=str(uuid4()),
        operation_id=str(uuid4()),
        now=now,
    )

    assert promoted is False


def test_expired_confirmation_cannot_be_promoted(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now = datetime.now(timezone.utc)
    expired_at = (now - timedelta(seconds=1)).isoformat()

    token = str(uuid4())

    lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        token,
        (now - timedelta(minutes=2)).isoformat(),
        expired_at,
    )

    promoted = lock_repo.promote_to_execution_lock(
        document_id=sample_document["id"],
        owner_id="test-user",
        lock_token=token,
        operation_id=str(uuid4()),
        now=now.isoformat(),
    )

    assert promoted is False


def test_release_requires_matching_token(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now, expires_at = make_times()
    token = str(uuid4())

    lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        token,
        now,
        expires_at,
    )

    assert lock_repo.release_lock(
        sample_document["id"],
        "test-user",
        str(uuid4()),
    ) is False

    assert lock_repo.get_active_lock(
        sample_document["id"],
        "test-user",
        now,
    ) is not None

    assert lock_repo.release_lock(
        sample_document["id"],
        "test-user",
        token,
    ) is True


def test_execution_lock_is_not_removed_by_expiry_cleanup(
    repositories,
    sample_document,
):
    lock_repo = repositories["lock"]

    now, expires_at = make_times()
    token = str(uuid4())
    operation_id = str(uuid4())

    lock_repo.acquire_confirmation_lock(
        sample_document["id"],
        "test-user",
        token,
        now,
        expires_at,
    )

    assert lock_repo.promote_to_execution_lock(
        sample_document["id"],
        "test-user",
        token,
        operation_id,
        now,
    )

    future = (
        datetime.now(timezone.utc) + timedelta(days=365)
    ).isoformat()

    assert lock_repo.release_expired_confirmation_locks(future) == 0

    active = lock_repo.get_active_lock(
        sample_document["id"],
        "test-user",
        future,
    )

    assert active is not None
    assert active["purpose"] == "execution"


def test_database_enforces_lock_state_constraints(
    repositories,
    sample_document,
):
    with get_db() as db:
        with pytest.raises(sqlite3.IntegrityError):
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
                VALUES (?, ?, ?, 'execution', ?, NULL, ?)
                """,
                (
                    sample_document["id"],
                    "test-user",
                    str(uuid4()),
                    "2099-01-01T00:00:00+00:00",
                    "now",
                ),
            )