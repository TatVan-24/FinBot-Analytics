
import json
from uuid import uuid4

import pytest

from tests.admission import admit_to_batch
from core.database import get_db, init_db
from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.ingestion_job_repository import IngestionJobRepository
from services.ingestion_stage1_service import Stage1IngestionService
from storage.local_file_storage import LocalFileStorage


PROCESS_NOW = "2026-12-18T10:00:30+00:00"
CLAIM_NOW = "2026-12-18T10:00:00+00:00"


@pytest.fixture
def stage1_integration_context(tmp_path, monkeypatch):
    database_path = tmp_path / "integration.db"

    monkeypatch.setattr(
        "core.database.DATABASE_PATH",
        database_path,
    )
    init_db()

    owner_id = "stage1-integration-user"
    document_id = str(uuid4())
    job_id = str(uuid4())

    storage = LocalFileStorage(tmp_path / "uploads")
    document_repository = DocumentRepository()
    job_repository = IngestionJobRepository()

    return {
        "owner_id": owner_id,
        "document_id": document_id,
        "job_id": job_id,
        "storage": storage,
        "document_repository": document_repository,
        "job_repository": job_repository,
    }


@pytest.mark.parametrize(
    ("extension", "content", "content_type"),
    [
        (
            "txt",
            (
                b"Revenue increased by 10 percent.\n\n"
                b"Operating costs remained stable."
            ),
            "text/plain",
        ),
        (
            "md",
            (
                b"# Financial Summary\n\n"
                b"Revenue increased by 10 percent.\n\n"
                b"## Operating Costs\n\n"
                b"Operating costs remained stable."
            ),
            "text/markdown",
        ),
    ],
)
def test_stage1_process_claim_integrates_real_file_parser_chunker_and_sqlite(
    stage1_integration_context,
    extension,
    content,
    content_type,
):
    context = stage1_integration_context

    owner_id = context["owner_id"]
    document_id = context["document_id"]
    job_id = context["job_id"]

    # Save a real source file in temporary upload storage.
    storage_key = context["storage"].save(
        content=content,
        extension=extension,
    )

    document = {
        "id": document_id,
        "owner_id": owner_id,
        "filename": f"financial.{extension}",
        "file_extension": extension,
        "content_type": content_type,
        "size_bytes": len(content),
        "storage_key": storage_key,
        "status": "uploaded",
        "created_at": CLAIM_NOW,
        "updated_at": CLAIM_NOW,
    }

    created_document = context["document_repository"].create(document)
    assert created_document["id"] == document_id

    job = {
        "id": job_id,
        "owner_id": owner_id,
        "document_id": document_id,
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": CLAIM_NOW,
        "updated_at": CLAIM_NOW,
    }

    created_job = context["job_repository"].create(
        job,
        now=CLAIM_NOW,
    )
    assert created_job.status == DocumentWriteStatus.CREATED
    admit_to_batch(job_id)

    # Claim through the real repository so the test uses a real
    # claim_generation, claim_id and lease.
    claimed = context["job_repository"].claim_next_job(
        owner_id=owner_id,
        now=CLAIM_NOW,
    )

    assert claimed.status == DocumentWriteStatus.UPDATED
    assert claimed.data["id"] == job_id

    claim = claimed.data

    # No fake parser, chunker, storage or repository dependencies.
    service = Stage1IngestionService(
        job_repository=context["job_repository"],
        document_repository=context["document_repository"],
        storage=context["storage"],
    )

    result = service.process_claim(
        job_id=job_id,
        owner_id=owner_id,
        claim_generation=claim["claim_generation"],
        claim_id=claim["claim_id"],
        now=PROCESS_NOW,
    )

    assert result.status == DocumentWriteStatus.CREATED
    assert result.data
    assert len(result.data) >= 1

    # Verify persisted chunks and checkpoint directly in the same
    # temporary SQLite database used by the real repositories.
    with get_db() as db:
        stored_job = db.execute(
            """
            SELECT status, stage1_completed_at
            FROM ingestion_jobs
            WHERE id = ? AND owner_id = ?
            """,
            (job_id, owner_id),
        ).fetchone()

        stored_chunks = db.execute(
            """
            SELECT
                id,
                owner_id,
                document_id,
                chunk_index,
                content,
                metadata_json,
                token_count
            FROM chunks
            WHERE document_id = ? AND owner_id = ?
            ORDER BY chunk_index
            """,
            (document_id, owner_id),
        ).fetchall()

    assert stored_job is not None
    assert stored_job["stage1_completed_at"] is not None

    # Stage 1 must leave the job running for the next pipeline stage.
    assert stored_job["status"] == "running"

    assert len(stored_chunks) == len(result.data)

    assert [row["chunk_index"] for row in stored_chunks] == list(
        range(1, len(stored_chunks) + 1)
    )

    combined_text = "\n".join(row["content"] for row in stored_chunks)

    assert "Revenue increased by 10 percent." in combined_text
    assert "Operating costs remained stable." in combined_text

    for row in stored_chunks:
        assert row["owner_id"] == owner_id
        assert row["document_id"] == document_id
        assert row["id"]
        assert row["content"].strip()
        assert row["token_count"] > 0

        metadata = json.loads(row["metadata_json"])

        assert metadata["schema_version"]
        assert metadata["char_count"] == len(row["content"])
        assert metadata["token_count"] == row["token_count"]
        assert metadata["source_block_ids"]
        assert metadata["block_types"]
        assert metadata["chunker_strategy"] == "structure_aware"
        assert isinstance(metadata["chunker_config"], dict)


def test_stage1_recovery_reclaim_rejects_stale_worker_and_reuses_checkpoint(
    stage1_integration_context,
):
    context = stage1_integration_context
    owner_id = context["owner_id"]
    document_id = context["document_id"]
    job_id = context["job_id"]

    content = (
        b"Revenue increased by 10 percent.\n\n"
        b"Operating costs remained stable."
    )

    storage_key = context["storage"].save(
        content=content,
        extension="txt",
    )

    document = {
        "id": document_id,
        "owner_id": owner_id,
        "filename": "financial.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": len(content),
        "storage_key": storage_key,
        "status": "uploaded",
        "created_at": CLAIM_NOW,
        "updated_at": CLAIM_NOW,
    }
    context["document_repository"].create(document)

    job = {
        "id": job_id,
        "owner_id": owner_id,
        "document_id": document_id,
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": CLAIM_NOW,
        "updated_at": CLAIM_NOW,
    }

    assert context["job_repository"].create(
        job,
        now=CLAIM_NOW,
    ).status == DocumentWriteStatus.CREATED
    admit_to_batch(job_id)

    service = Stage1IngestionService(
        job_repository=context["job_repository"],
        document_repository=context["document_repository"],
        storage=context["storage"],
    )

    # 1. Worker A claims the job.
    first_claim_result = context["job_repository"].claim_next_job(
        owner_id=owner_id,
        now=CLAIM_NOW,
    )

    assert first_claim_result.status == DocumentWriteStatus.UPDATED
    first_claim = first_claim_result.data

    # 2. Worker A completes Stage 1.
    first_result = service.process_claim(
        job_id=job_id,
        owner_id=owner_id,
        claim_generation=first_claim["claim_generation"],
        claim_id=first_claim["claim_id"],
        now=PROCESS_NOW,
    )

    assert first_result.status == DocumentWriteStatus.CREATED
    assert first_result.data

    def read_persisted_chunks():
        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    id,
                    owner_id,
                    document_id,
                    chunk_index,
                    content,
                    metadata_json,
                    token_count,
                    created_at
                FROM chunks
                WHERE document_id = ? AND owner_id = ?
                ORDER BY chunk_index
                """,
                (document_id, owner_id),
            ).fetchall()

            return [dict(row) for row in rows]

    original_chunks = read_persisted_chunks()

    assert len(original_chunks) == len(first_result.data)
    assert len(original_chunks) > 0

    # 3. Simulate Worker A stopping and its lease expiring.
    # Use the exact expiration boundary to verify strict expiration.
    recovery_result = context["job_repository"].reclaim_expired_jobs(
        owner_id=owner_id,
        now=first_claim["lease_expires_at"],
    )

    assert recovery_result.status == DocumentWriteStatus.UPDATED
    assert len(recovery_result.data) == 1
    assert recovery_result.data[0]["status"] == "queued"
    assert recovery_result.data[0]["claim_id"] is None

    # 4. Worker B claims the recovered job.
    second_claim_result = context["job_repository"].claim_next_job(
        owner_id=owner_id,
        now="2026-12-18T10:02:01+00:00",
    )

    assert second_claim_result.status == DocumentWriteStatus.UPDATED
    second_claim = second_claim_result.data

    assert second_claim["attempt"] == first_claim["attempt"] + 1
    assert (
        second_claim["claim_generation"]
        == first_claim["claim_generation"] + 1
    )
    assert second_claim["claim_id"] != first_claim["claim_id"]

    # 5. Worker A must be rejected after Worker B has acquired a new claim.
    stale_worker_result = service.process_claim(
        job_id=job_id,
        owner_id=owner_id,
        claim_generation=first_claim["claim_generation"],
        claim_id=first_claim["claim_id"],
        now="2026-12-18T10:02:02+00:00",
    )

    assert (
        stale_worker_result.status
        == DocumentWriteStatus.INVALID_TRANSITION
    )
    assert read_persisted_chunks() == original_chunks

    # 6. Worker B retries Stage 1.
    # Existing checkpoint must prevent duplicate chunk persistence.
    retry_result = service.process_claim(
        job_id=job_id,
        owner_id=owner_id,
        claim_generation=second_claim["claim_generation"],
        claim_id=second_claim["claim_id"],
        now="2026-12-18T10:02:02+00:00",
    )

    assert retry_result.status == DocumentWriteStatus.ALREADY_COMPLETED

    # 7. Verify persistence is unchanged.
    final_chunks = read_persisted_chunks()

    assert final_chunks == original_chunks
    assert len(final_chunks) == len(first_result.data)

    current_job = context["job_repository"].get_by_id(
        job_id,
        owner_id,
    )

    assert current_job["status"] == "running"
    assert current_job["stage1_completed_at"] is not None
    assert current_job["claim_generation"] == second_claim["claim_generation"]
    assert current_job["claim_id"] == second_claim["claim_id"]
