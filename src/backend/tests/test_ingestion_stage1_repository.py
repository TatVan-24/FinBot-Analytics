
import sqlite3
from uuid import uuid4

import pytest

from core.database import get_db, init_db
from repositories.document_repository import DocumentRepository
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.ingestion_stage1_repository import (
    IngestionStage1Repository,
)
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryReason,
    RepositoryResult,
)
from repositories.ingestion_batch_repository import IngestionBatchRepository

@pytest.fixture
def stage1_context(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "core.database.DATABASE_PATH",
        tmp_path / "test_stage1.db",
    )
    init_db()

    owner_id = "stage1-test-user"
    document_id = str(uuid4())
    job_id = str(uuid4())
    now = "2026-12-18T10:00:00+00:00"

    document = {
        "id": document_id,
        "owner_id": owner_id,
        "filename": "financial.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": 100,
        "storage_key": f"uploads/{uuid4()}.txt",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }

    assert DocumentRepository().create(document)["id"] == document_id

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
        "created_at": now,
        "updated_at": now,
    }

    job_repo = IngestionJobRepository()
    assert job_repo.create(job, now=now).status == (
        DocumentWriteStatus.CREATED
    )

    batch_repo = IngestionBatchRepository()

    batch_result = batch_repo.create_batch_atomic(
        owner_id=owner_id,
        namespace_id="default",
        generation_id="stage1-test-generation",
        compatibility={
            "embedding": {
                "provider": "fake",
                "model": "fake-model",
                "dimension": 3,
            },
            "chunking": {
                "implementation_version": "structure-aware-v1",
                "config": {"strategy": "structure_aware"},
            },
        },
        document_job_pairs=[(document_id, job_id)],
        now=now,
    )
    assert batch_result.status == DocumentWriteStatus.CREATED

    batch = batch_result.data

    transition = batch_repo.update_status(
        batch_id=batch["id"],
        owner_id=owner_id,
        expected_status="provisioning",
        new_status="queued",
        now=now,
    )
    assert transition.status == DocumentWriteStatus.UPDATED

    claimed = job_repo.claim_next_job(owner_id, now=now)
    assert claimed.status == DocumentWriteStatus.UPDATED

    return {
        "owner_id": owner_id,
        "document_id": document_id,
        "job_id": job_id,
        "job_repository": job_repo,
        "repository": IngestionStage1Repository(),
        "claim": claimed.data,
    }


def make_chunks(context, created_at="2026-12-18T10:00:30+00:00"):
    return [
        {
            "id": "chunk-stage1-001",
            "owner_id": context["owner_id"],
            "document_id": context["document_id"],
            "chunk_index": 1,
            "content": "Revenue increased by 10 percent.",
            "metadata_json": '{"schema_version": 1}',
            "token_count": 8,
            "created_at": created_at,
        },
        {
            "id": "chunk-stage1-002",
            "owner_id": context["owner_id"],
            "document_id": context["document_id"],
            "chunk_index": 2,
            "content": "Operating costs remained stable.",
            "metadata_json": '{"schema_version": 1}',
            "token_count": 7,
            "created_at": created_at,
        },
    ]


def complete(context, chunks, now="2026-12-18T10:00:30+00:00",
             claim_generation=None):
    claim = context["claim"]

    return context["repository"].complete_stage1(
        job_id=context["job_id"],
        owner_id=context["owner_id"],
        document_id=context["document_id"],
        claim_generation=(
            claim["claim_generation"]
            if claim_generation is None
            else claim_generation
        ),
        claim_id=claim["claim_id"],
        chunks=chunks,
        now=now,
    )


def read_stage1_state(context):
    with get_db() as db:
        job = db.execute(
            """
            SELECT stage1_completed_at
            FROM ingestion_jobs
            WHERE id = ?
            """,
            (context["job_id"],),
        ).fetchone()

        chunks = db.execute(
            """
            SELECT *
            FROM chunks
            WHERE document_id = ?
            ORDER BY chunk_index
            """,
            (context["document_id"],),
        ).fetchall()

    return job["stage1_completed_at"], [dict(row) for row in chunks]


def test_stage1_persists_chunks_and_checkpoint_atomically(
    stage1_context,
):
    context = stage1_context
    chunks = make_chunks(context)

    result = complete(context, chunks)

    assert result.status == DocumentWriteStatus.CREATED
    assert len(result.data) == 2
    assert [item["chunk_index"] for item in result.data] == [1, 2]

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint == "2026-12-18T10:00:30+00:00"
    assert len(stored_chunks) == 2

    # Stage 1 must not mark the ingestion job as succeeded.
    job = IngestionJobRepository().get_by_id(
        context["job_id"],
        context["owner_id"],
    )
    assert job["status"] == "running"


def test_stage1_retry_with_new_timestamps_returns_already_completed(
    stage1_context,
):
    context = stage1_context

    first_chunks = make_chunks(context)
    first = complete(context, first_chunks)

    assert first.status == DocumentWriteStatus.CREATED

    retry_chunks = make_chunks(
        context,
        created_at="2026-12-18T10:00:45+00:00",
    )
    retry = complete(context, retry_chunks)

    assert retry.status == DocumentWriteStatus.ALREADY_COMPLETED
    assert len(retry.data) == 2

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint == "2026-12-18T10:00:30+00:00"
    assert len(stored_chunks) == 2


def test_stage1_retry_with_changed_content_is_rejected(
    stage1_context,
):
    context = stage1_context

    assert complete(
        context,
        make_chunks(context),
    ).status == DocumentWriteStatus.CREATED

    changed_chunks = make_chunks(context)
    changed_chunks[0]["content"] = "Changed content."

    result = complete(context, changed_chunks)

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is not None
    assert stored_chunks[0]["content"] == (
        "Revenue increased by 10 percent."
    )
    assert result.reason == RepositoryReason.CHECKPOINT_CONFLICT


@pytest.mark.parametrize(
    "mutation",
    [
        "duplicate_id",
        "invalid_index",
        "boolean_token_count",
    ],
)
def test_stage1_rejects_invalid_chunk_identity_before_writing(
    stage1_context,
    mutation,
):
    context = stage1_context
    chunks = make_chunks(context)

    if mutation == "duplicate_id":
        chunks[1]["id"] = chunks[0]["id"]
    elif mutation == "boolean_token_count":
        chunks[0]["token_count"] = True        
    else:
        chunks[1]["chunk_index"] = 1

    result = complete(context, chunks)

    assert result.status == DocumentWriteStatus.INVALID_INPUT

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert stored_chunks == []


def test_stage1_database_conflict_rolls_back_all_new_chunks(
    stage1_context,
):
    context = stage1_context
    chunks = make_chunks(context)

    # Simulate an unexpected existing row at chunk_index=1.
    conflicting_row = {
        **chunks[0],
        "id": "pre-existing-chunk",
        "content": "Pre-existing content.",
    }

    with get_db() as db:
        db.execute(
            """
            INSERT INTO chunks (
                id, owner_id, document_id, chunk_index,
                content, metadata_json, token_count, created_at
            )
            VALUES (
                :id, :owner_id, :document_id, :chunk_index,
                :content, :metadata_json, :token_count, :created_at
            )
            """,
            conflicting_row,
        )

    with pytest.raises(sqlite3.IntegrityError):
        complete(context, chunks)

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert len(stored_chunks) == 1
    assert stored_chunks[0]["id"] == "pre-existing-chunk"


def test_stage1_rejects_exactly_expired_lease(
    stage1_context,
):
    context = stage1_context
    lease_expires_at = context["claim"]["lease_expires_at"]

    result = complete(
        context,
        make_chunks(context),
        now=lease_expires_at,
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert stored_chunks == []
    assert result.reason == RepositoryReason.CLAIM_EXPIRED


def test_stage1_rejects_stale_claim_generation(
    stage1_context,
):
    context = stage1_context
    old_generation = context["claim"]["claim_generation"] - 1

    result = complete(
        context,
        make_chunks(context),
        claim_generation=old_generation,
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert stored_chunks == []
    assert result.reason == RepositoryReason.CLAIM_MISMATCH


def test_stage1_rejects_fenced_user_gate(
    stage1_context,
):
    context = stage1_context
    operation_id = str(uuid4())
    now = "2026-12-18T10:00:30+00:00"

    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id, operation_id, state, created_at, updated_at
            )
            VALUES (?, ?, 'fenced', ?, ?)
            """,
            (
                context["owner_id"],
                operation_id,
                now,
                now,
            ),
        )

    result = complete(context, make_chunks(context))

    assert result.status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert stored_chunks == []


def test_stage1_checkpoint_failure_rolls_back_inserted_chunks(
    stage1_context,
):
    context = stage1_context

    with get_db() as db:
        db.execute(
            """
            CREATE TRIGGER reject_stage1_checkpoint
            BEFORE UPDATE OF stage1_completed_at ON ingestion_jobs
            BEGIN
                SELECT RAISE(ABORT, 'simulated checkpoint failure');
            END;
            """
        )

    with pytest.raises(sqlite3.IntegrityError):
        complete(context, make_chunks(context))

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is None
    assert stored_chunks == []

def test_stage1_rejects_checkpoint_when_persisted_chunks_are_missing(
    stage1_context,
):
    context = stage1_context

    first = complete(context, make_chunks(context))
    assert first.status == DocumentWriteStatus.CREATED

    # Simulate inconsistent persisted state after checkpoint.
    with get_db() as db:
        db.execute(
            """
            DELETE FROM chunks
            WHERE document_id = ? AND chunk_index = 2
            """,
            (context["document_id"],),
        )

    retry = complete(context, make_chunks(context))

    assert retry.status == DocumentWriteStatus.INVALID_TRANSITION

    checkpoint, stored_chunks = read_stage1_state(context)

    assert checkpoint is not None
    assert len(stored_chunks) == 1

def validate_claim(context, **overrides):
    claim = context["claim"]

    args = {
        "job_id": context["job_id"],
        "owner_id": context["owner_id"],
        "claim_generation": claim["claim_generation"],
        "claim_id": claim["claim_id"],
        "now": "2026-12-18T10:00:30+00:00",
    }
    args.update(overrides)

    return IngestionJobRepository().validate_claim(**args)


def test_validate_claim_returns_authorized_job(stage1_context):
    context = stage1_context

    result = validate_claim(context)

    assert result.status == DocumentWriteStatus.VALIDATED
    assert result.data["id"] == context["job_id"]
    assert result.data["document_id"] == context["document_id"]
    assert result.data["status"] == "running"


def test_validate_claim_rejects_missing_job(stage1_context):
    context = stage1_context

    result = validate_claim(
        context,
        job_id=str(uuid4()),
    )

    assert result.status == DocumentWriteStatus.JOB_NOT_FOUND


@pytest.mark.parametrize(
    "overrides",
    [
        {"claim_generation": 0},
        {"claim_id": "stale-claim-id"},
    ],
)
def test_validate_claim_rejects_stale_claim(
    stage1_context,
    overrides,
):
    result = validate_claim(stage1_context, **overrides)

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION
    assert result.reason == RepositoryReason.CLAIM_MISMATCH


def test_validate_claim_rejects_expired_lease(stage1_context):
    context = stage1_context
    lease_expires_at = context["claim"]["lease_expires_at"]

    result = validate_claim(
        context,
        now=lease_expires_at,
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION
    assert result.reason == RepositoryReason.CLAIM_EXPIRED


def test_validate_claim_rejects_non_running_job(stage1_context):
    context = stage1_context

    with get_db() as db:
        db.execute(
            """
            UPDATE ingestion_jobs
            SET status = 'failed'
            WHERE id = ?
            """,
            (context["job_id"],),
        )

    result = validate_claim(context)

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION
    assert result.reason == RepositoryReason.INVALID_STATE

def test_validate_claim_rejects_fenced_gate(stage1_context):
    context = stage1_context
    operation_id = str(uuid4())
    now = "2026-12-18T10:00:30+00:00"

    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id, operation_id, state, created_at, updated_at
            )
            VALUES (?, ?, 'fenced', ?, ?)
            """,
            (
                context["owner_id"],
                operation_id,
                now,
                now,
            ),
        )

    result = validate_claim(context)

    assert result.status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED


def test_validate_claim_rejects_document_lock_without_gate(
    stage1_context,
):
    context = stage1_context
    now = "2026-12-18T10:00:30+00:00"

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
            VALUES (?, ?, ?, 'execution', ?, ?, ?)
            """,
            (
                context["document_id"],
                context["owner_id"],
                str(uuid4()),
                None,
                str(uuid4()),
                now,
            ),
        )

    result = validate_claim(context)

    assert result.status == DocumentWriteStatus.DOCUMENT_LOCKED
