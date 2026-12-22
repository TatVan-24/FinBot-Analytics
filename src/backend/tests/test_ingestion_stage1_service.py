
import json
from types import SimpleNamespace

from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryReason,
    RepositoryResult,
)
from services.ingestion_stage1_service import (
    Stage1IngestionService,
    chunk_to_persistence_record,
)


class FakeJobRepository:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def validate_claim(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class FakeDocumentRepository:
    def __init__(self, document):
        self.document = document
        self.calls = []

    def get_by_id(self, document_id, owner_id):
        self.calls.append((document_id, owner_id))
        return self.document


class FakeStorage:
    def __init__(self, content=b"Revenue increased."):
        self.content = content
        self.calls = []

    def read(self, storage_key):
        self.calls.append(storage_key)
        return self.content


class FakeChunker:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def chunk(self, blocks):
        self.calls.append(blocks)
        return self.chunks


class FakeStage1Repository:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def complete_stage1(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def make_chunk():
    return SimpleNamespace(
        schema_version="1",
        chunk_id="sha256-chunk-id",
        document_id="document-1",
        chunk_index=1,
        text="Revenue increased.",
        char_count=18,
        token_count=3,
        source_type="txt",
        source_block_ids=["block-1"],
        page_numbers=[],
        heading_context=[],
        block_types=["paragraph"],
        chunker_strategy="structure_aware",
        chunker_config={"max_tokens": 512, "overlap": 100},
    )


def make_service(
    *,
    claim_status=DocumentWriteStatus.VALIDATED,
    stage1_result=None,
):
    job_result = RepositoryResult(
        status=claim_status,
        data={
            "id": "job-1",
            "document_id": "document-1",
            "status": "running",
        },
    )
    document = {
        "id": "document-1",
        "owner_id": "user-1",
        "file_extension": "txt",
        "storage_key": "uploads/source.txt",
    }

    job_repo = FakeJobRepository(job_result)
    document_repo = FakeDocumentRepository(document)
    storage = FakeStorage()
    chunker = FakeChunker([make_chunk()])
    if stage1_result is None:
        stage1_result = RepositoryResult(
            status=DocumentWriteStatus.CREATED,
            data=[{"id": "sha256-chunk-id"}],
        )

    stage1_repo = FakeStage1Repository(stage1_result)

    service = Stage1IngestionService(
        job_repository=job_repo,
        document_repository=document_repo,
        stage1_repository=stage1_repo,
        storage=storage,
        chunker=chunker,
    )

    return (
        service,
        job_repo,
        document_repo,
        storage,
        chunker,
        stage1_repo,
    )


def test_invalid_claim_stops_before_document_lookup_and_file_read():
    service, _, document_repo, storage, chunker, stage1_repo = (
        make_service(
            claim_status=DocumentWriteStatus.INVALID_TRANSITION,
        )
    )

    result = service.process_claim(
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
    )

    assert result.status == DocumentWriteStatus.INVALID_TRANSITION
    assert document_repo.calls == []
    assert storage.calls == []
    assert chunker.calls == []
    assert stage1_repo.calls == []


def test_process_claim_runs_pipeline_and_commits_mapped_chunks():
    (
        service,
        job_repo,
        document_repo,
        storage,
        chunker,
        stage1_repo,
    ) = make_service()

    result = service.process_claim(
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
    )

    assert result.status == DocumentWriteStatus.CREATED

    assert job_repo.calls[0]["job_id"] == "job-1"
    assert document_repo.calls == [("document-1", "user-1")]
    assert storage.calls == ["uploads/source.txt"]
    assert len(chunker.calls) == 1

    commit = stage1_repo.calls[0]
    assert commit["job_id"] == "job-1"
    assert commit["document_id"] == "document-1"
    assert commit["claim_generation"] == 1
    assert commit["claim_id"] == "claim-1"

    persisted = commit["chunks"]
    assert len(persisted) == 1

    record = persisted[0]
    assert record["id"] == "sha256-chunk-id"
    assert record["owner_id"] == "user-1"
    assert record["document_id"] == "document-1"
    assert record["chunk_index"] == 1
    assert record["content"] == "Revenue increased."
    assert record["token_count"] == 3

    metadata = json.loads(record["metadata_json"])
    assert metadata["schema_version"] == "1"
    assert metadata["char_count"] == 18
    assert metadata["source_block_ids"] == ["block-1"]
    assert metadata["chunker_strategy"] == "structure_aware"


def test_mapping_uses_chunk_id_as_persisted_primary_key():
    record = chunk_to_persistence_record(
        chunk=make_chunk(),
        owner_id="user-1",
        created_at="2026-12-18T10:00:00+00:00",
    )

    assert record["id"] == "sha256-chunk-id"
    assert record["created_at"] == "2026-12-18T10:00:00+00:00"
    assert json.loads(record["metadata_json"])["chunker_config"] == {
        "max_tokens": 512,
        "overlap": 100,
    }

def test_process_claim_preserves_stage1_repository_reason():
    expected_result = RepositoryResult(
        status=DocumentWriteStatus.INVALID_TRANSITION,
        reason=RepositoryReason.CHECKPOINT_CONFLICT,
    )

    service, _, _, _, _, _ = make_service(
        stage1_result=expected_result,
    )

    result = service.process_claim(
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
    )

    assert result is expected_result
    assert result.reason == RepositoryReason.CHECKPOINT_CONFLICT