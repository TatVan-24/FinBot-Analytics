from datetime import datetime, timezone
from uuid import uuid4

import pytest

import core.database as database
from core.database import get_db, init_db
from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    IngestionJobStatus,
)
from repositories.ingestion_batch_repository import (
    IngestionBatchRepository,
)
from repositories.ingestion_job_repository import (
    IngestionJobRepository,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "app.db")
    init_db()
    return {
        "doc_repo": DocumentRepository(),
        "job_repo": IngestionJobRepository(),
        "batch_repo": IngestionBatchRepository(),
    }


def _seed_doc_with_job(env, owner_id, doc_id, job_id, now):
    env["doc_repo"].create({
        "id": doc_id,
        "owner_id": owner_id,
        "filename": f"{doc_id}.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": 10,
        "storage_key": f"k-{doc_id}",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    })
    env["job_repo"].create({
        "id": job_id,
        "owner_id": owner_id,
        "document_id": doc_id,
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }, now=now)


def _admit_batch(env, owner_id, pairs, now, namespace_id="default"):
    result = env["batch_repo"].create_batch_atomic(
        owner_id=owner_id,
        namespace_id=namespace_id,
        generation_id=f"gen-{uuid4().hex}",
        compatibility={"embedding": {}, "chunking": {}},
        document_job_pairs=pairs,
        now=now,
    )
    assert result.status == DocumentWriteStatus.CREATED
    batch = result.data
    env["batch_repo"].update_status(
        batch_id=batch["id"],
        owner_id=owner_id,
        expected_status="provisioning",
        new_status="queued",
        now=now,
    )
    return batch


def _force_job_failed_and_batch_failed(env, batch_id, owner_id, job_id, now):
    """Test helper: simulate job failed + batch failed state."""
    with get_db() as db:
        db.execute(
            "UPDATE ingestion_jobs SET status = 'failed' WHERE id = ? AND owner_id = ?",
            (job_id, owner_id),
        )
        db.execute(
            "UPDATE ingestion_batches SET status = 'failed' WHERE id = ? AND owner_id = ?",
            (batch_id, owner_id),
        )


def test_retry_requeues_failed_job_and_resets_membership(env):
    now = _now()
    owner_id = "user-1"
    doc_id = "doc-1"
    job_id = "job-1"
    _seed_doc_with_job(env, owner_id, doc_id, job_id, now)
    batch = _admit_batch(env, owner_id, [(doc_id, job_id)], now)

    _force_job_failed_and_batch_failed(env, batch["id"], owner_id, job_id, now)

    result = env["batch_repo"].retry_batch_atomic(
        batch_id=batch["id"],
        owner_id=owner_id,
        now=now,
    )
    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["requeued_jobs"] == 1

    with get_db() as db:
        job = db.execute(
            "SELECT status FROM ingestion_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        assert job["status"] == "queued"
        membership = db.execute(
            "SELECT status FROM ingestion_batch_documents WHERE job_id = ?",
            (job_id,),
        ).fetchone()
        assert membership["status"] == "pending"
        batch_row = db.execute(
            "SELECT status FROM ingestion_batches WHERE id = ?",
            (batch["id"],),
        ).fetchone()
        assert batch_row["status"] == "queued"


def test_retry_rolls_back_when_membership_not_pending(env):
    """Invariant: if membership was already indexed (inconsistent), retry must rollback."""
    now = _now()
    owner_id = "user-1"
    doc_id = "doc-1"
    job_id = "job-1"
    _seed_doc_with_job(env, owner_id, doc_id, job_id, now)
    batch = _admit_batch(env, owner_id, [(doc_id, job_id)], now)

    _force_job_failed_and_batch_failed(env, batch["id"], owner_id, job_id, now)

    # Corrupt membership to 'indexed' — inconsistent with failed job.
    with get_db() as db:
        db.execute(
            "UPDATE ingestion_batch_documents SET status = 'indexed' WHERE job_id = ?",
            (job_id,),
        )

    result = env["batch_repo"].retry_batch_atomic(
        batch_id=batch["id"],
        owner_id=owner_id,
        now=now,
    )
    assert result.status == DocumentWriteStatus.INVALID_TRANSITION

    with get_db() as db:
        # Rollback: job vẫn failed, batch vẫn failed.
        job = db.execute(
            "SELECT status FROM ingestion_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        assert job["status"] == "failed"
        batch_row = db.execute(
            "SELECT status FROM ingestion_batches WHERE id = ?",
            (batch["id"],),
        ).fetchone()
        assert batch_row["status"] == "failed"