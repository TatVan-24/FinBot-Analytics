import pytest
from unittest.mock import MagicMock
from services.ingestion_stage2_service import Stage2IngestionService
from rag.chunking.schemas import generate_chunk_id
from repositories.rag_namespace_repository import RagNamespaceRepository

@pytest.fixture
def mock_namespace_repo():
    return MagicMock(spec=RagNamespaceRepository)

@pytest.fixture
def mock_chunk_repo():
    repo = MagicMock()

    document_id = "doc-1"
    chunk_index = 1
    content = "test content"

    repo.get_by_document.return_value = [
        {
            "id": generate_chunk_id(
                document_id,
                chunk_index,
                content,
            ),
            "document_id": document_id,
            "chunk_index": chunk_index,
            "content": content,
            "token_count": 5,
            "metadata_json": (
                '{"schema_version": "1.0", '
                '"source_type": "txt", '
                '"source_block_ids": ["b1"], '
                '"page_numbers": [1], '
                '"heading_context": [], '
                '"block_types": ["paragraph"], '
                '"chunker_strategy": "structure_aware", '
                '"chunker_config": {}}'
            ),
        }
    ]

    return repo

@pytest.fixture
def mock_embedding_service():
    return MagicMock()


@pytest.fixture
def mock_indexing_service():
    return MagicMock()


@pytest.fixture
def stage2_service(mock_chunk_repo, mock_namespace_repo, mock_embedding_service, mock_indexing_service):
    return Stage2IngestionService(
        chunk_repo=mock_chunk_repo,
        namespace_repo=mock_namespace_repo,
        embedding_service=mock_embedding_service,
        indexing_service=mock_indexing_service,
    )

def test_process_stage2_forwards_generation_id(
    stage2_service,
    mock_indexing_service,
):
    """Stage 2 must forward the exact generation_id to IndexingService."""
    stage2_service.process_stage2(
        document_id="doc-1",
        owner_id="user-1",
        job_id="job-1",
        generation_id="gen-explicit-1",
        claim_generation=1,
        claim_id="claim-1",
    )

    mock_indexing_service.index_chunks.assert_called_once()
    kwargs = mock_indexing_service.index_chunks.call_args.kwargs
    assert kwargs["generation_id"] == "gen-explicit-1"
    assert kwargs["job_id"] == "job-1"
    assert kwargs["owner_id"] == "user-1"
    assert kwargs["claim_generation"] == 1
    assert kwargs["claim_id"] == "claim-1"


def test_process_stage2_rejects_empty_generation_id(
    stage2_service,
    mock_indexing_service,
):
    """Empty generation_id must fail before touching IndexingService."""
    with pytest.raises(ValueError, match="generation_id"):
        stage2_service.process_stage2(
            document_id="doc-1",
            owner_id="user-1",
            job_id="job-1",
            generation_id="",
            claim_generation=1,
            claim_id="claim-1",
        )

    mock_indexing_service.index_chunks.assert_not_called()


def test_process_stage2_propagates_indexing_errors(
    stage2_service,
    mock_indexing_service,
):
    """Errors raised by IndexingService must propagate unchanged."""
    from rag.indexing.generation import GenerationNotFoundError

    mock_indexing_service.index_chunks.side_effect = GenerationNotFoundError(
        "generation not found"
    )

    with pytest.raises(GenerationNotFoundError):
        stage2_service.process_stage2(
            document_id="doc-1",
            owner_id="user-1",
            job_id="job-1",
            generation_id="gen-missing",
            claim_generation=1,
            claim_id="claim-1",
        )