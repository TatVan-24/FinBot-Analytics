from datetime import datetime, timezone
from uuid import uuid4

import pytest

from core.database import init_db
from repositories.chunk_repository import ChunkRepository
from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    IngestionJobStatus,
)
from repositories.ingestion_job_repository import IngestionJobRepository


@pytest.fixture
def setup(tmp_path, monkeypatch):
    import core.database as database

    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "app.db")
    init_db()
    return {
        "doc_repo": DocumentRepository(),
        "job_repo": IngestionJobRepository(),
    }


def _seed_doc_and_job(setup, owner_id, doc_id):
    now = datetime.now(timezone.utc).isoformat()
    setup["doc_repo"].create({
        "id": doc_id,
        "owner_id": owner_id,
        "filename": "test.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": 10,
        "storage_key": f"k-{doc_id}",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    })
    setup["job_repo"].create({
        "id": f"job-{doc_id}",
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
    return now


def test_finalize_updates_membership_atomically(setup):
    from core.database import get_db

    owner_id = "user-1"
    doc_id = "doc-1"
    job_id = "job-doc-1"
    batch_id = "batch-1"
    now = _seed_doc_and_job(setup, owner_id, doc_id)

    with get_db() as db:
        # Seed batch + membership in pending state.
        db.execute(
            """
            INSERT INTO ingestion_batches (
                id, owner_id, namespace_id, generation_id,
                status, compatibility_json, created_at, updated_at
            )
            VALUES (?, ?, 'default', 'gen-1', 'processing', '{}', ?, ?)
            """,
            (batch_id, owner_id, now, now),
        )
        db.execute(
            """
            INSERT INTO ingestion_batch_documents (
                batch_id, document_id, owner_id, job_id,
                status, created_at
            )
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (batch_id, doc_id, owner_id, job_id, now),
        )
        db.execute(
            "UPDATE ingestion_jobs SET batch_id = ?, generation_id = ? WHERE id = ?",
            (batch_id, "gen-1", job_id),
        )

    claim = setup["job_repo"].claim_next_job(owner_id=owner_id, now=now)
    assert claim.status == DocumentWriteStatus.UPDATED
    job = claim.data

    finalize = setup["job_repo"].finalize_ingestion_claim(
        job_id=job_id,
        owner_id=owner_id,
        document_id=doc_id,
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now=now,
    )
    assert finalize.status == DocumentWriteStatus.UPDATED

    with get_db() as db:
        membership = db.execute(
            "SELECT status FROM ingestion_batch_documents WHERE job_id = ?",
            (job_id,),
        ).fetchone()
        assert membership["status"] == "indexed"