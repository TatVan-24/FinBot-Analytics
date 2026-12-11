
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from core.database import init_db
from repositories.document_repository import DocumentRepository
from repositories.dataset_repository import DatasetRepository
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.chunk_repository import ChunkRepository
from repositories.analysis_run_repository import AnalysisRunRepository


@pytest.fixture
def repositories():
    init_db()
    return {
        "document": DocumentRepository(),
        "dataset": DatasetRepository(),
        "job": IngestionJobRepository(),
        "chunk": ChunkRepository(),
        "analysis": AnalysisRunRepository(),
    }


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

    assert created["id"] == sample_dataset["id"]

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
    assert created["status"] == "queued"
    assert len(repo.list("test-user", status="queued")) >= 1
    assert repo.get_by_id(job["id"], "another-user") is None

    updated = repo.update_status(
        job_id=job["id"],
        owner_id="test-user",
        status="running",
        updated_at=now,
        started_at=now,
        increment_attempt=True,
    )

    assert updated is True

    result = repo.get_by_id(job["id"], "test-user")
    assert result["status"] == "running"
    assert result["attempt"] == 1

    assert repo.update_status(
        job_id=job["id"],
        owner_id="another-user",
        status="failed",
        updated_at=now,
    ) is False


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

    assert len(created) == 2
    assert [item["chunk_index"] for item in created] == [0, 1]

    assert len(
        repo.get_by_document(source_document["id"], "test-user")
    ) == 2

    assert repo.get_by_document(
        source_document["id"], "another-user"
    ) == []

    assert repo.delete_by_document(
        source_document["id"], "another-user"
    ) == 0

    assert repo.delete_by_document(
        source_document["id"], "test-user"
    ) == 2


def test_analysis_run_create_list_and_update(
    repositories, sample_dataset
):
    dataset = repositories["dataset"].create(sample_dataset)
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
