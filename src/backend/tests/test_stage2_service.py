import pytest
from unittest.mock import MagicMock

from core.exceptions import InvariantViolationError
from repositories.rag_namespace_repository import RagNamespaceRepository
from services.ingestion_stage2_service import Stage2IngestionService
from rag.chunking.schemas import generate_chunk_id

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
def mock_namespace_repo():
    return MagicMock(spec=RagNamespaceRepository)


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


def test_process_stage2_resolves_building_generation(stage2_service, mock_namespace_repo, mock_indexing_service):
    """Stage 2 phải resolve đúng building generation và truyền generation_id xuống IndexingService."""
    mock_namespace_repo.get_building_generation.return_value = {"id": "gen-building-1", "status": "building"}
    
    stage2_service.process_stage2(
        document_id="doc-1",
        owner_id="user-1",
        lease_expires_at="2099-01-01T00:00:00Z",
        namespace="custom-ns",
    )
    
    mock_namespace_repo.get_building_generation.assert_called_once_with("custom-ns")
    mock_indexing_service.index_chunks.assert_called_once()
    call_kwargs = mock_indexing_service.index_chunks.call_args.kwargs
    assert call_kwargs["generation_id"] == "gen-building-1"


def test_process_stage2_raises_when_no_building_generation(stage2_service, mock_namespace_repo, mock_indexing_service):
    """Khi không có building generation, Stage 2 phải raise ValueError và KHÔNG gọi IndexingService."""
    # ✅ FIX: Đã thêm mock_indexing_service vào tham số hàm
    mock_namespace_repo.get_building_generation.return_value = None
    
    with pytest.raises(ValueError, match="No building generation found for namespace 'default'"):
        stage2_service.process_stage2(
            document_id="doc-1",
            owner_id="user-1",
            lease_expires_at="2099-01-01T00:00:00Z",
            namespace="default",
        )
        
    mock_namespace_repo.get_building_generation.assert_called_once_with("default")
    mock_indexing_service.index_chunks.assert_not_called()


def test_process_stage2_propagates_invariant_violation(stage2_service, mock_namespace_repo, mock_indexing_service):
    """Nếu repository phát hiện nhiều building generation, lỗi phải được propagate nguyên vẹn."""
    mock_namespace_repo.get_building_generation.side_effect = InvariantViolationError("Multiple building generations")
    
    with pytest.raises(InvariantViolationError):
        stage2_service.process_stage2(
            document_id="doc-1",
            owner_id="user-1",
            lease_expires_at="2099-01-01T00:00:00Z",
            namespace="default",
        )
        
    mock_indexing_service.index_chunks.assert_not_called()