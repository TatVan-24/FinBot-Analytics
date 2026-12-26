
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from core.database import init_db
from repositories.document_repository import DocumentRepository
from repositories.dataset_repository import DatasetRepository
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.chunk_repository import ChunkRepository
from repositories.analysis_run_repository import AnalysisRunRepository
from repositories.document_lock_repository import DocumentLockRepository
from repositories.document_write_contracts import (
    DocumentLockPurpose,
    DocumentWriteStatus,
    IngestionJobStatus,
)
from core.database import get_db, init_db
from repositories.ingestion_batch_repository import (
    IngestionBatchRepository,
)

@pytest.fixture
def repositories(tmp_path, monkeypatch):
    test_database = tmp_path / "test_app.db"

    monkeypatch.setattr(
        "core.database.DATABASE_PATH",
        test_database,
    )

    init_db()

    return {
        "document": DocumentRepository(),
        "dataset": DatasetRepository(),
        "job": IngestionJobRepository(),
        "chunk": ChunkRepository(),
        "analysis": AnalysisRunRepository(),
        "lock": DocumentLockRepository(),
    }

def admit_jobs_to_batch(
    repositories,
    *,
    owner_id: str,
    document_job_pairs: list[tuple[str, str]],
    now: str,
    namespace_id: str = "default",
    generation_id: str | None = None,
) -> dict:
    """Admit queued jobs into a batch for repository tests.

    Production claim_next_job requires batch_id, generation_id,
    and a pending membership. This helper creates all three in one
    transaction, mirroring the batch lifecycle contract.
    """
    if generation_id is None:
        generation_id = f"gen-{uuid4().hex}"

    batch_repo = IngestionBatchRepository()
    result = batch_repo.create_batch_atomic(
        owner_id=owner_id,
        namespace_id=namespace_id,
        generation_id=generation_id,
        compatibility={"embedding": {}, "chunking": {}},
        document_job_pairs=document_job_pairs,
        now=now,
    )
    assert result.status == DocumentWriteStatus.CREATED, (
        f"admit_jobs_to_batch failed: {result.status}"
    )

    batch = result.data
    transition = batch_repo.update_status(
        batch_id=batch["id"],
        owner_id=owner_id,
        expected_status="provisioning",
        new_status="queued",
        now=now,
    )
    assert transition.status == DocumentWriteStatus.UPDATED, (
        f"batch transition failed: {transition.status}"
    )
    return transition.data

@pytest.fixture
def source_document(repositories):
    now = datetime.now(timezone.utc).isoformat()
    document = {
        "id": str(uuid4()),
        "owner_id": "test-user",
        "filename": "financial_data.csv",
        "file_extension": "csv",
        "content_type": "text/csv",
        "size_bytes": 1024,
        "storage_key": f"uploads/{uuid4()}.csv",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }
    repositories["document"].create(document)
    return document


@pytest.fixture
def sample_dataset(source_document):
    now = datetime.now(timezone.utc).isoformat()
    return {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "name": "Financial CSV",
        "source_type": "csv",
        "schema_json": '{"columns": ["date", "price"]}',
        "row_count": 100,
        "metadata_json": "{}",
        "data_storage_key": None,
        "created_at": now,
        "updated_at": now,
    }


def test_dataset_crud_and_owner_isolation(
    repositories, sample_dataset
):
    repo = repositories["dataset"]
    created = repo.create(sample_dataset)

    assert created.status == DocumentWriteStatus.CREATED
    assert created.data["id"] == sample_dataset["id"]

    assert repo.get_by_id(
        sample_dataset["id"], "another-user"
    ) is None

    assert len(repo.list("test-user", sample_dataset["document_id"])) == 1

    assert repo.delete(sample_dataset["id"], "another-user") is False
    assert repo.delete(sample_dataset["id"], "test-user") is True
    assert repo.get_by_id(sample_dataset["id"], "test-user") is None


def test_ingestion_job_create_list_and_update(
    repositories, source_document
):
    repo = repositories["job"]
    now = datetime.now(timezone.utc).isoformat()

    job = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    created = repo.create(job)

    assert created.status == DocumentWriteStatus.CREATED
    assert created.data["status"] == "queued"
    assert len(repo.list("test-user", status="queued")) >= 1
    assert repo.get_by_id(job["id"], "another-user") is None

    updated = repo.update_status(
        job_id=job["id"],
        owner_id="test-user",
        status="running",
        updated_at=now,
        started_at=now,
        increment_attempt=True,
        document_id=job["document_id"],
        expected_status="queued",
    )

    assert updated.status == DocumentWriteStatus.UPDATED
    assert updated.data["status"] == "running"

    result = repo.get_by_id(job["id"], "test-user")
    assert result["status"] == "running"
    assert result["attempt"] == 1

    result = repo.update_status(
        job_id=job["id"],
        owner_id="another-user",
        document_id=job["document_id"],
        status="failed",
        expected_status="running",
        updated_at=now,
    )

    assert result.status == DocumentWriteStatus.JOB_NOT_FOUND


def test_chunk_create_get_and_delete(
    repositories, source_document
):
    repo = repositories["chunk"]
    now = datetime.now(timezone.utc).isoformat()

    chunks = [
        {
            "id": str(uuid4()),
            "owner_id": source_document["owner_id"],
            "document_id": source_document["id"],
            "chunk_index": index,
            "content": f"Financial content {index}",
            "metadata_json": "{}",
            "token_count": 10,
            "created_at": now,
        }
        for index in range(2)
    ]

    created = repo.create_many(chunks)

    assert created.status == DocumentWriteStatus.CREATED
    assert len(created.data) == 2
    assert [item["chunk_index"] for item in created.data] == [0, 1]

    assert len(
        repo.get_by_document(source_document["id"], "test-user")
    ) == 2

    assert repo.get_by_document(
        source_document["id"], "another-user"
    ) == []

    assert repo.delete_by_document(
        source_document["id"],
        "another-user",
        "operation-without-gate",
    ).status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    assert repo.delete_by_document(
        source_document["id"],
        "test-user",
        "operation-without-gate",
    ).status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    assert len(
        repo.get_by_document(source_document["id"], "test-user")
    ) == 2

def test_analysis_run_create_list_and_update(
    repositories, sample_dataset
):
    dataset_result = repositories["dataset"].create(sample_dataset)

    assert dataset_result.status == DocumentWriteStatus.CREATED
    dataset = dataset_result.data
    repo = repositories["analysis"]
    now = datetime.now(timezone.utc).isoformat()

    analysis = {
        "id": str(uuid4()),
        "owner_id": dataset["owner_id"],
        "dataset_id": dataset["id"],
        "analysis_type": "anomaly_detection",
        "model_name": "test-model",
        "model_version": "1.0",
        "parameters_json": "{}",
        "status": "pending",
        "result_json": None,
        "result_storage_key": None,
        "error_message": None,
        "created_at": now,
        "completed_at": None,
    }

    created = repo.create(analysis)

    assert created["status"] == "pending"
    assert repo.get_by_id(
        analysis["id"], "another-user"
    ) is None

    assert len(
        repo.list("test-user", dataset_id=dataset["id"])
    ) == 1

    updated = repo.update_status(
        analysis_id=analysis["id"],
        owner_id="test-user",
        status="completed",
        updated_result_json='{"anomalies": 3}',
        completed_at=now,
    )

    assert updated is True

    result = repo.get_by_id(analysis["id"], "test-user")
    assert result["status"] == "completed"
    assert result["result_json"] == '{"anomalies": 3}'

    assert repo.update_status(
        analysis_id=analysis["id"],
        owner_id="another-user",
        status="failed",
    ) is False

def test_chunk_get_by_ids_preserves_input_order(
    repositories, source_document
):
    repo = repositories["chunk"]
    now = datetime.now(timezone.utc).isoformat()

    chunks = [
        {
            "id": str(uuid4()),
            "owner_id": source_document["owner_id"],
            "document_id": source_document["id"],
            "chunk_index": index,
            "content": f"Financial content {index}",
            "metadata_json": "{}",
            "token_count": 10,
            "created_at": now,
        }
        for index in range(3)
    ]

    repo.create_many(chunks)

    result = repo.get_by_ids(
        chunk_ids=[
            chunks[2]["id"],
            chunks[0]["id"],
            chunks[1]["id"],
        ],
        owner_id="test-user",
    )

    assert [item["id"] for item in result] == [
        chunks[2]["id"],
        chunks[0]["id"],
        chunks[1]["id"],
    ]


def test_chunk_get_by_ids_enforces_owner(
    repositories, source_document
):
    repo = repositories["chunk"]
    now = datetime.now(timezone.utc).isoformat()

    chunk = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "chunk_index": 0,
        "content": "Private financial content",
        "metadata_json": "{}",
        "token_count": 10,
        "created_at": now,
    }

    repo.create_many([chunk])

    result = repo.get_by_ids(
        chunk_ids=[chunk["id"]],
        owner_id="another-user",
    )

    assert result == []


def test_chunk_get_by_ids_handles_empty_and_missing_ids(
    repositories,
):
    repo = repositories["chunk"]

    assert repo.get_by_ids([], "test-user") == []

    assert repo.get_by_ids(
        ["nonexistent-id"],
        "test-user",
    ) == []


def test_chunk_lookup_by_ids_classifies_results(
    repositories, source_document
):
    repo = repositories["chunk"]
    document_repo = repositories["document"]
    now = datetime.now(timezone.utc).isoformat()

    own_chunk = {
        "id": str(uuid4()),
        "owner_id": "test-user",
        "document_id": source_document["id"],
        "chunk_index": 0,
        "content": "Own financial content",
        "metadata_json": "{}",
        "token_count": 10,
        "created_at": now,
    }

    foreign_document = {
        "id": str(uuid4()),
        "owner_id": "another-user",
        "filename": "private.csv",
        "file_extension": "csv",
        "content_type": "text/csv",
        "size_bytes": 1024,
        "storage_key": f"uploads/{uuid4()}.csv",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }

    document_repo.create(foreign_document)

    foreign_chunk = {
        "id": str(uuid4()),
        "owner_id": "another-user",
        "document_id": foreign_document["id"],
        "chunk_index": 0,
        "content": "Private financial content",
        "metadata_json": "{}",
        "token_count": 10,
        "created_at": now,
    }

    repo.create_many([own_chunk])
    repo.create_many([foreign_chunk])

    missing_id = "nonexistent-chunk"

    result = repo.lookup_by_ids(
        chunk_ids=[
            foreign_chunk["id"],
            missing_id,
            own_chunk["id"],
            own_chunk["id"],
        ],
        owner_id="test-user",
    )

    assert [chunk["id"] for chunk in result.chunks] == [
        own_chunk["id"]
    ]

    assert result.missing_ids == [missing_id]

    assert result.ownership_mismatch_ids == [
        foreign_chunk["id"]
    ]

    assert result.document_relationship_mismatch_ids == []


def test_chunk_lookup_by_ids_handles_empty_input(
    repositories,
):
    result = repositories["chunk"].lookup_by_ids(
        chunk_ids=[],
        owner_id="test-user",
    )

    assert result.chunks == []
    assert result.missing_ids == []
    assert result.ownership_mismatch_ids == []
    assert result.document_relationship_mismatch_ids == []


def test_chunk_get_by_ids_remains_backward_compatible(
    repositories,
):
    repo = repositories["chunk"]

    assert repo.get_by_ids([], "test-user") == []

    assert repo.get_by_ids(
        ["nonexistent-id"],
        "test-user",
    ) == []

def test_dataset_creation_is_blocked_by_execution_lock(
    repositories,
    sample_dataset,
):
    now = sample_dataset["created_at"]
    lock_repo = repositories["lock"]

    lock = lock_repo.acquire_confirmation_lock(
        document_id=sample_dataset["document_id"],
        owner_id=sample_dataset["owner_id"],
        lock_token=str(uuid4()),
        now=now,
        expires_at="9999-12-31T23:59:59+00:00",
    )
    assert lock is not None

    result = repositories["dataset"].create(
        sample_dataset,
        now=now,
    )

    assert result.status == DocumentWriteStatus.DOCUMENT_LOCKED
    assert result.data is None


def test_chunk_creation_is_blocked_by_document_lock(
    repositories,
    source_document,
):
    now = source_document["created_at"]

    lock = repositories["lock"].acquire_confirmation_lock(
        document_id=source_document["id"],
        owner_id=source_document["owner_id"],
        lock_token=str(uuid4()),
        now=now,
        expires_at="9999-12-31T23:59:59+00:00",
    )
    assert lock is not None

    chunk = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "chunk_index": 0,
        "content": "Financial content",
        "metadata_json": "{}",
        "token_count": 10,
        "created_at": now,
    }

    result = repositories["chunk"].create_many(
        [chunk],
        now=now,
    )

    assert result.status == DocumentWriteStatus.DOCUMENT_LOCKED


def test_ingestion_job_claim_is_blocked_by_document_lock(
    repositories,
    source_document,
):
    now = source_document["created_at"]

    job = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": IngestionJobStatus.QUEUED.value,
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    created = repositories["job"].create(job, now=now)
    assert created.status == DocumentWriteStatus.CREATED

    lock = repositories["lock"].acquire_confirmation_lock(
        document_id=source_document["id"],
        owner_id=source_document["owner_id"],
        lock_token=str(uuid4()),
        now=now,
        expires_at="9999-12-31T23:59:59+00:00",
    )
    assert lock is not None

    result = repositories["job"].update_status(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        status=IngestionJobStatus.RUNNING.value,
        expected_status=IngestionJobStatus.QUEUED.value,
        updated_at=now,
        now=now,
        started_at=now,
        increment_attempt=True,
    )

    assert result.status == DocumentWriteStatus.DOCUMENT_LOCKED

    stored_job = repositories["job"].get_by_id(
        job["id"],
        job["owner_id"],
    )
    assert stored_job["status"] == IngestionJobStatus.QUEUED.value
    assert stored_job["attempt"] == 0


def test_running_job_can_finish_after_document_lock(
    repositories,
    source_document,
):
    now = source_document["created_at"]

    job = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": IngestionJobStatus.QUEUED.value,
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    created = repositories["job"].create(job, now=now)
    assert created.status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id=job["owner_id"],
        document_job_pairs=[(job["document_id"], job["id"])],
        now=now,
    )
    claimed = repositories["job"].claim_next_job(
        owner_id=job["owner_id"],
        now=now,
    )

    assert claimed.status == DocumentWriteStatus.UPDATED
    claim = claimed.data

    lock = repositories["lock"].acquire_confirmation_lock(
        document_id=source_document["id"],
        owner_id=source_document["owner_id"],
        lock_token=str(uuid4()),
        now=now,
        expires_at="9999-12-31T23:59:59+00:00",
    )
    assert lock is not None

    result = repositories["job"].finalize_ingestion_claim(
        job_id=claim["id"],
        owner_id=claim["owner_id"],
        document_id=claim["document_id"],
        claim_generation=claim["claim_generation"],
        claim_id=claim["claim_id"],
        now=now,
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["status"] == IngestionJobStatus.SUCCEEDED.value
    assert repositories["document"].get_by_id(
        source_document["id"],
        source_document["owner_id"],
    )["status"] == "ready"

def test_claim_next_job_assigns_claim_identity(
    repositories,
    source_document,
):
    repo = repositories["job"]
    now = source_document["created_at"]
    owner_id = f"claim-identity-{uuid4()}"

    document = {
        **source_document,
        "id": str(uuid4()),
        "owner_id": owner_id,
        "filename": "claim_identity.csv",
        "storage_key": f"uploads/{uuid4()}.csv",
    }

    created_document = repositories["document"].create(document)
    assert created_document["id"] == document["id"]

    job = {
        "id": str(uuid4()),
        "owner_id": owner_id,
        "document_id": document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": IngestionJobStatus.QUEUED.value,
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    assert repo.create(job, now=now).status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id=owner_id,
        document_job_pairs=[(document["id"], job["id"])],
        now=now,
    )
    result = repo.claim_next_job(
        owner_id=owner_id,
        now=now,
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["id"] == job["id"]
    assert result.data["status"] == IngestionJobStatus.RUNNING.value
    assert result.data["attempt"] == 1
    assert result.data["claim_generation"] == 1
    assert result.data["claim_id"] is not None

    stored = repo.get_by_id(job["id"], owner_id)

    assert stored["claim_generation"] == 1
    assert stored["claim_id"] == result.data["claim_id"]


def test_claim_next_job_returns_job_not_found_when_queue_empty(
    repositories,
):
    result = repositories["job"].claim_next_job(
        owner_id="empty-queue-user",
    )

    assert result.status == DocumentWriteStatus.JOB_NOT_FOUND
    assert result.data is None


def test_claim_next_job_skips_document_locked_candidate(
    repositories,
    source_document,
):
    repo = repositories["job"]
    now = source_document["created_at"]
    owner_id = f"skip-locked-{uuid4()}"

    first_document = {
        **source_document,
        "id": str(uuid4()),
        "owner_id": owner_id,
        "filename": "first.csv",
        "storage_key": f"uploads/{uuid4()}.csv",
    }

    second_document = {
        **source_document,
        "id": str(uuid4()),
        "owner_id": owner_id,
        "filename": "second.csv",
        "storage_key": f"uploads/{uuid4()}.csv",
    }

    created_first = repositories["document"].create(first_document)
    created_second = repositories["document"].create(second_document)

    assert created_first["id"] == first_document["id"]
    assert created_second["id"] == second_document["id"]

    first_job = {
        "id": str(uuid4()),
        "owner_id": owner_id,
        "document_id": first_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": IngestionJobStatus.QUEUED.value,
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    second_job = {
        **first_job,
        "id": str(uuid4()),
        "document_id": second_document["id"],
    }

    assert repo.create(first_job, now=now).status == DocumentWriteStatus.CREATED
    assert repo.create(second_job, now=now).status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id=owner_id,
        document_job_pairs=[
            (first_document["id"], first_job["id"]),
            (second_document["id"], second_job["id"]),
        ],
        now=now,
    )
    lock = repositories["lock"].acquire_confirmation_lock(
        document_id=first_document["id"],
        owner_id=owner_id,
        lock_token=str(uuid4()),
        now=now,
        expires_at="9999-12-31T23:59:59+00:00",
    )

    assert lock is not None

    result = repo.claim_next_job(
        owner_id=owner_id,
        now=now,
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["id"] == second_job["id"]

    blocked_job = repo.get_by_id(first_job["id"], owner_id)
    assert blocked_job["status"] == IngestionJobStatus.QUEUED.value
    assert blocked_job["attempt"] == 0


def test_claim_next_job_respects_fenced_gate(
    repositories,
    source_document,
):
    repo = repositories["job"]
    now = source_document["created_at"]

    job = {
        "id": str(uuid4()),
        "owner_id": "test-user",
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    assert repo.create(job, now=now).status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id="test-user",
        document_job_pairs=[(source_document["id"], job["id"])],
        now=now,
    )
    operation_id = str(uuid4())

    try:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO user_document_gates (
                    owner_id,
                    operation_id,
                    state,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, 'fenced', ?, ?)
                """,
                (
                    "test-user",
                    operation_id,
                    now,
                    now,
                ),
            )

        result = repo.claim_next_job(
            owner_id="test-user",
            now=now,
        )

        assert result.status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED

        stored = repo.get_by_id(job["id"], "test-user")
        assert stored["status"] == "queued"
        assert stored["attempt"] == 0

    finally:
        with get_db() as db:
            db.execute(
                """
                DELETE FROM user_document_gates
                WHERE owner_id = ?
                  AND operation_id = ?
                """,
                ("test-user", operation_id),
            )


def test_claim_initializes_lease(repositories, source_document):
    repo = repositories["job"]
    now = "2026-12-17T10:00:00+00:00"

    created = repo.create({
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    })
    admit_jobs_to_batch(
        repositories,
        owner_id=created.data["owner_id"],
        document_job_pairs=[(created.data["document_id"], created.data["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(source_document["owner_id"], now=now)

    assert claimed.status == DocumentWriteStatus.UPDATED
    assert claimed.data["id"] == created.data["id"]
    assert claimed.data["claim_generation"] == 1
    assert claimed.data["claim_id"]
    assert claimed.data["lease_expires_at"] == "2026-12-17T10:02:00+00:00"


def test_heartbeat_extends_lease(repositories, source_document):
    repo = repositories["job"]
    now = "2026-12-17T10:00:00+00:00"

    created = repo.create({
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    })
    admit_jobs_to_batch(
        repositories,
        owner_id=created.data["owner_id"],
        document_job_pairs=[(created.data["document_id"], created.data["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(source_document["owner_id"], now=now)
    job = claimed.data

    result = repo.heartbeat(
        job_id=job["id"],
        owner_id=job["owner_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-17T10:00:30+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["lease_expires_at"] == "2026-12-17T10:02:30+00:00"


def test_heartbeat_rejects_exact_expiration(repositories, source_document):
    repo = repositories["job"]
    now = "2026-12-17T10:00:00+00:00"

    created = repo.create({
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    })
    admit_jobs_to_batch(
        repositories,
        owner_id=created.data["owner_id"],
        document_job_pairs=[(created.data["document_id"], created.data["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(source_document["owner_id"], now=now)
    job = claimed.data

    result = repo.heartbeat(
        job_id=job["id"],
        owner_id=job["owner_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now=job["lease_expires_at"],
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION


def test_claimed_job_cannot_complete_without_claim_identity(
    repositories, source_document
):
    repo = repositories["job"]
    now = "2026-12-17T10:00:00+00:00"

    created = repo.create({
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    })
    admit_jobs_to_batch(
        repositories,
        owner_id=created.data["owner_id"],
        document_job_pairs=[(created.data["document_id"], created.data["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(source_document["owner_id"], now=now)
    job = claimed.data

    result = repo.update_status(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        status="succeeded",
        expected_status="running",
        updated_at="2026-12-17T10:00:30+00:00",
        now="2026-12-17T10:00:30+00:00",
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION
    assert repo.get_by_id(job["id"], job["owner_id"])["status"] == "running"

    # Supplying valid claim identity must not bypass the dedicated
    # ingestion lifecycle operations.
    result_with_identity = repo.update_status(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        status="succeeded",
        expected_status="running",
        updated_at="2026-12-17T10:00:30+00:00",
        now="2026-12-17T10:00:30+00:00",
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
    )

    assert (
        result_with_identity.status
        == DocumentWriteStatus.INVALID_TRANSITION
    )
    assert repo.get_by_id(
        job["id"], job["owner_id"]
    )["status"] == "running"

def _create_claimed_job_for_recovery(
    repositories,
    source_document,
    owner_prefix="recovery",
):
    repo = repositories["job"]
    now = "2026-12-17T10:00:00+00:00"
    owner_id = f"{owner_prefix}-{uuid4()}"

    document = {
        **source_document,
        "id": str(uuid4()),
        "owner_id": owner_id,
        "filename": "recovery.txt",
        "storage_key": f"uploads/{uuid4()}.txt",
    }

    created_document = repositories["document"].create(document)
    assert created_document["id"] == document["id"]

    job = {
        "id": str(uuid4()),
        "owner_id": owner_id,
        "document_id": document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    assert repo.create(job, now=now).status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id=owner_id,
        document_job_pairs=[(document["id"], job["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(owner_id, now=now)
    assert claimed.status == DocumentWriteStatus.UPDATED

    return repo, claimed.data


def test_reclaim_expired_job_returns_it_to_queue(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    old_generation = job["claim_generation"]

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:02:00+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert len(result.data) == 1

    recovered = result.data[0]
    assert recovered["status"] == "queued"
    assert recovered["attempt"] == 1
    assert recovered["claim_generation"] == old_generation
    assert recovered["claim_id"] is None
    assert recovered["lease_expires_at"] is None
    assert recovered["started_at"] is None
    assert recovered["completed_at"] is None

    # The next claim increments both attempt and claim generation.
    next_claim = repo.claim_next_job(
        job["owner_id"],
        now="2026-12-17T10:02:01+00:00",
    )

    assert next_claim.status == DocumentWriteStatus.UPDATED
    assert next_claim.data["attempt"] == 2
    assert next_claim.data["claim_generation"] == old_generation + 1
    assert next_claim.data["claim_id"] != job["claim_id"]

def test_reclaim_preserves_processing_document(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:02:00+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert len(result.data) == 1
    assert result.data[0]["status"] == "queued"

    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )

    assert document["status"] == "processing"


def test_reclaim_self_heals_uploaded_document(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    # Simulate a legacy inconsistent state:
    # the job is running, but its document is still uploaded.
    with get_db() as db:
        db.execute(
            """
            UPDATE documents
            SET status = 'uploaded'
            WHERE id = ? AND owner_id = ?
            """,
            (job["document_id"], job["owner_id"]),
        )

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:02:00+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert len(result.data) == 1
    assert result.data[0]["status"] == "queued"

    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )

    assert document["status"] == "processing"

def test_reclaim_does_not_reclaim_before_lease_expiration(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:01:59+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data == []

    current = repo.get_by_id(job["id"], job["owner_id"])
    assert current["status"] == "running"
    assert current["claim_id"] == job["claim_id"]


def test_reclaim_fails_job_after_max_attempts(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    # Simulate a job that has reached the configured maximum.
    with get_db() as db:
        db.execute(
            """
            UPDATE ingestion_jobs
            SET attempt = 3
            WHERE id = ? AND owner_id = ?
            """,
            (job["id"], job["owner_id"]),
        )

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:02:00+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert len(result.data) == 1

    failed = result.data[0]
    assert failed["status"] == "failed"
    assert failed["attempt"] == 3
    assert failed["claim_id"] is None
    assert failed["lease_expires_at"] is None
    assert failed["completed_at"] == "2026-12-17T10:02:00+00:00"
    assert "Maximum ingestion attempts" in failed["error_message"]
    assert failed["error_code"] == "MAX_ATTEMPTS_EXCEEDED"
    assert failed["failed_stage"] == "recovery"
    assert failed["failed_at"] == "2026-12-17T10:02:00+00:00"
    assert failed["failed_by"] == "recovery"

    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert document["status"] == "failed"


def test_recovery_fail_job_revalidates_lease_after_heartbeat(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document
    )

    with get_db() as db:
        db.execute(
            """
            UPDATE ingestion_jobs
            SET attempt = 3
            WHERE id = ? AND owner_id = ?
            """,
            (job["id"], job["owner_id"]),
        )

    heartbeat = repo.heartbeat(
        job_id=job["id"],
        owner_id=job["owner_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-17T10:00:30+00:00",
    )
    assert heartbeat.status == DocumentWriteStatus.UPDATED
    assert heartbeat.data["lease_expires_at"] == "2026-12-17T10:02:30+00:00"

    stale_recovery = repo.recovery_fail_job(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-17T10:02:00+00:00",
    )
    assert stale_recovery.status == DocumentWriteStatus.INVALID_TRANSITION

    still_running = repo.get_by_id(job["id"], job["owner_id"])
    still_processing = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert still_running["status"] == "running"
    assert still_running["lease_expires_at"] == "2026-12-17T10:02:30+00:00"
    assert still_processing["status"] == "processing"

    recovered = repo.recovery_fail_job(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-17T10:02:30+00:00",
    )
    assert recovered.status == DocumentWriteStatus.UPDATED
    assert recovered.data["status"] == "failed"
    assert recovered.data["error_code"] == "MAX_ATTEMPTS_EXCEEDED"

    failed_document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert failed_document["status"] == "failed"


def test_reclaim_exhausted_admitted_job_fences_draining_gate(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document, owner_prefix="recovery-gate"
    )

    operation_id = str(uuid4())
    now = "2026-12-17T10:00:00+00:00"

    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id, operation_id, state, created_at, updated_at
            )
            VALUES (?, ?, 'draining', ?, ?)
            """,
            (job["owner_id"], operation_id, now, now),
        )

        db.execute(
            """
            UPDATE ingestion_jobs
            SET admitted_operation_id = ?,
                attempt = 3
            WHERE id = ? AND owner_id = ?
            """,
            (operation_id, job["id"], job["owner_id"]),
        )

    result = repo.reclaim_expired_jobs(
        owner_id=job["owner_id"],
        now="2026-12-17T10:02:00+00:00",
    )

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data[0]["status"] == "failed"

    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert document["status"] == "failed"

    with get_db() as db:
        gate = db.execute(
            """
            SELECT state
            FROM user_document_gates
            WHERE owner_id = ? AND operation_id = ?
            """,
            (job["owner_id"], operation_id),
        ).fetchone()

    assert gate["state"] == "fenced"



def _create_claimed_lifecycle_job(repositories, source_document):
    repo = repositories["job"]
    now = "2026-12-21T10:00:00+00:00"
    job = {
        "id": str(uuid4()),
        "owner_id": source_document["owner_id"],
        "document_id": source_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
    }
    assert repo.create(job, now=now).status == DocumentWriteStatus.CREATED
    admit_jobs_to_batch(
        repositories,
        owner_id=job["owner_id"],
        document_job_pairs=[(job["document_id"], job["id"])],
        now=now,
    )
    claimed = repo.claim_next_job(owner_id=job["owner_id"], now=now)
    assert claimed.status == DocumentWriteStatus.UPDATED
    return repo, claimed.data


def test_claim_sets_document_processing_atomically(
    repositories, source_document
):
    repo, job = _create_claimed_lifecycle_job(repositories, source_document)
    document = repositories["document"].get_by_id(
        source_document["id"], source_document["owner_id"]
    )
    assert job["status"] == "running"
    assert document["status"] == "processing"


def test_finalize_ingestion_claim_marks_job_and_document_ready(
    repositories, source_document
):
    repo, job = _create_claimed_lifecycle_job(repositories, source_document)
    finalized_at = "2026-12-21T10:00:30+00:00"
    result = repo.finalize_ingestion_claim(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now=finalized_at,
    )
    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["status"] == "succeeded"
    assert result.data["claim_id"] is None
    assert result.data["lease_expires_at"] is None
    assert result.data["completed_at"] == finalized_at
    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert document["status"] == "ready"


def test_finalize_rejects_stale_or_expired_claim(
    repositories, source_document
):
    repo, job = _create_claimed_lifecycle_job(repositories, source_document)
    stale = repo.finalize_ingestion_claim(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"] - 1,
        claim_id=job["claim_id"],
        now="2026-12-21T10:00:30+00:00",
    )
    assert stale.status == DocumentWriteStatus.INVALID_TRANSITION
    expired = repo.finalize_ingestion_claim(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now=job["lease_expires_at"],
    )
    assert expired.status == DocumentWriteStatus.INVALID_TRANSITION
    current = repo.get_by_id(job["id"], job["owner_id"])
    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert current["status"] == "running"
    assert document["status"] == "processing"


def test_fail_ingestion_claim_marks_job_and_document_failed(
    repositories, source_document
):
    repo, job = _create_claimed_lifecycle_job(repositories, source_document)
    failed_at = "2026-12-21T10:00:45+00:00"
    result = repo.fail_ingestion_claim(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        error_code="UNSUPPORTED_CONTENT",
        error_message="The source content cannot be parsed.",
        failed_stage="stage1.parse",
        failed_by="worker-01",
        now=failed_at,
    )
    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["status"] == "failed"
    assert result.data["error_code"] == "UNSUPPORTED_CONTENT"
    assert result.data["failed_stage"] == "stage1.parse"
    assert result.data["failed_at"] == failed_at
    assert result.data["failed_by"] == "worker-01"
    assert result.data["claim_id"] is None
    assert result.data["lease_expires_at"] is None
    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert document["status"] == "failed"


def test_retry_ingestion_claim_keeps_document_processing(
    repositories, source_document
):
    repo, job = _create_claimed_lifecycle_job(repositories, source_document)
    result = repo.retry_ingestion_claim(
        job_id=job["id"],
        owner_id=job["owner_id"],
        document_id=job["document_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-21T10:00:50+00:00",
    )
    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["status"] == "queued"
    assert result.data["attempt"] == 1
    assert result.data["claim_id"] is None
    assert result.data["lease_expires_at"] is None
    document = repositories["document"].get_by_id(
        job["document_id"], job["owner_id"]
    )
    assert document["status"] == "processing"
    next_claim = repo.claim_next_job(
        owner_id=job["owner_id"],
        now="2026-12-21T10:00:51+00:00",
    )
    assert next_claim.status == DocumentWriteStatus.UPDATED
    assert next_claim.data["attempt"] == 2

def test_heartbeat_is_blocked_by_fenced_gate(
    repositories,
    source_document,
):
    repo, job = _create_claimed_job_for_recovery(
        repositories, source_document, owner_prefix="heartbeat-gate"
    )

    operation_id = str(uuid4())
    now = "2026-12-17T10:00:00+00:00"

    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id, operation_id, state, created_at, updated_at
            )
            VALUES (?, ?, 'fenced', ?, ?)
            """,
            (job["owner_id"], operation_id, now, now),
        )

        db.execute(
            """
            UPDATE ingestion_jobs
            SET admitted_operation_id = ?
            WHERE id = ? AND owner_id = ?
            """,
            (operation_id, job["id"], job["owner_id"]),
        )

    result = repo.heartbeat(
        job_id=job["id"],
        owner_id=job["owner_id"],
        claim_generation=job["claim_generation"],
        claim_id=job["claim_id"],
        now="2026-12-17T10:00:30+00:00",
    )

    assert result.status == DocumentWriteStatus.USER_DOCUMENTS_LOCKED

    current = repo.get_by_id(job["id"], job["owner_id"])
    assert current["lease_expires_at"] == job["lease_expires_at"]


def test_global_claim_skips_fenced_owner_and_claims_next_owner(
    repositories,
    source_document,
):
    repo = repositories["job"]
    document_repo = repositories["document"]

    claim_now = "2026-12-21T10:00:00+00:00"
    owner_a = f"global-claim-a-{uuid4()}"
    owner_b = f"global-claim-b-{uuid4()}"

    def create_document_and_job(owner_id, filename, created_at):
        document = {
            **source_document,
            "id": str(uuid4()),
            "owner_id": owner_id,
            "filename": filename,
            "storage_key": f"uploads/{uuid4()}.csv",
            "status": "uploaded",
            "created_at": created_at,
            "updated_at": created_at,
        }

        created_document = document_repo.create(document)
        assert created_document["id"] == document["id"]

        job = {
            "id": str(uuid4()),
            "owner_id": owner_id,
            "document_id": document["id"],
            "job_type": "KNOWLEDGE_INDEXING",
            "status": IngestionJobStatus.QUEUED.value,
            "attempt": 0,
            "error_message": None,
            "started_at": None,
            "completed_at": None,
            "created_at": created_at,
            "updated_at": created_at,
        }

        created_job = repo.create(job, now=claim_now)
        assert created_job.status == DocumentWriteStatus.CREATED
        admit_jobs_to_batch(
            repositories,
            owner_id=owner_id,
            document_job_pairs=[(document["id"], job["id"])],
            now=claim_now,
            namespace_id=f"test-global-claim-{owner_id}",
        )
        return job

    # Owner A's job is older and must be skipped because its gate is fenced.
    job_a = create_document_and_job(
        owner_a,
        "owner_a.csv",
        "2026-12-21T09:00:00+00:00",
    )

    # Owner B's job is the next eligible candidate.
    job_b = create_document_and_job(
        owner_b,
        "owner_b.csv",
        "2026-12-21T09:01:00+00:00",
    )

    operation_id = str(uuid4())

    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id,
                operation_id,
                state,
                created_at,
                updated_at
            )
            VALUES (?, ?, 'fenced', ?, ?)
            """,
            (owner_a, operation_id, claim_now, claim_now),
        )

    result = repo.claim_next_job(now=claim_now)

    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data is not None
    assert result.data["owner_id"] == owner_b
    assert result.data["id"] == job_b["id"]

    stored_a = repo.get_by_id(job_a["id"], owner_a)
    stored_b = repo.get_by_id(job_b["id"], owner_b)

    # Fenced owner's job must remain untouched.
    assert stored_a["status"] == IngestionJobStatus.QUEUED.value
    assert stored_a["attempt"] == 0

    # Global worker must continue to the next eligible tenant.
    assert stored_b["status"] == IngestionJobStatus.RUNNING.value
    assert stored_b["attempt"] == 1
    assert stored_b["claim_generation"] == 1
    assert stored_b["claim_id"] is not None
