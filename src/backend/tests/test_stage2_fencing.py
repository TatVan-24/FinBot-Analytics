import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock

from rag.chunking.schemas import Chunk
from rag.chunking.identity import generate_chunk_id
from rag.chunking.structure_aware import CHUNKER_IMPLEMENTATION_VERSION
from rag.indexing.service import IndexingService
from rag.indexing.store import SQLiteIndexStore
from rag.embedding.schemas import EmbeddedChunk

# ✅ Dùng chính xác version thật từ module, không hardcode
_CHUNKER_STRATEGY = "structure_aware"
_CHUNKER_CONFIG = {
    "max_tokens": 500,
    "overlap_tokens": 0,
    "encoding_name": "cl100k_base",
}
_GENERATION_ID = "gen-1"


@pytest.fixture
def mock_embedding_service():
    service = MagicMock()

    def embed_side_effect(chunks):
        return [
            EmbeddedChunk(
                chunk_id=chunk.chunk_id,
                vector=[0.1, 0.2, 0.3],
                model="test-model",
                dimension=3,
                provider="test-provider"
            )
            for chunk in chunks
        ]

    service.embed_chunks = MagicMock(side_effect=embed_side_effect)
    return service


@pytest.fixture
def index_store(tmp_path):
    db_path = tmp_path / "test_index.db"
    store = SQLiteIndexStore(db_path=db_path)
    
    # ✅ TẠO GENERATION THẬT TRONG index.db
    # Build compatibility descriptor khớp CHÍNH XÁC với logic IndexingService
    compatibility = {
        "embedding": {
            "provider": "test-provider",
            "model": "test-model",
            "dimension": 3,
        },
        "chunking": {
            "implementation_version": CHUNKER_IMPLEMENTATION_VERSION,
            "config": {
                **_CHUNKER_CONFIG,
                "strategy": _CHUNKER_STRATEGY,
            },
        },
    }
    
    # Tạo generation trong database thật (không mock)
    store.generations.create_generation(
        generation_id=_GENERATION_ID,
        creation_operation_id="stage2-fencing-test-operation",
        compatibility=compatibility,
    )
    
    return store


@pytest.fixture
def indexing_service(mock_embedding_service, index_store):
    return IndexingService(
        embedding_service=mock_embedding_service,
        store=index_store
    )


def _create_valid_chunk() -> Chunk:
    """Helper: tạo Chunk hợp lệ với deterministic chunk_id."""
    document_id = "doc-1"
    chunk_index = 1
    text = "test"

    chunk_id = generate_chunk_id(document_id, chunk_index, text)

    return Chunk(
        schema_version="1.0",
        chunk_id=chunk_id,
        document_id=document_id,
        chunk_index=chunk_index,
        text=text,
        char_count=len(text),
        token_count=1,
        source_type="txt",
        source_block_ids=["block-1"],
        page_numbers=[1],
        heading_context=["Heading 1"],
        block_types=["paragraph"],
        chunker_strategy=_CHUNKER_STRATEGY,
        chunker_config=_CHUNKER_CONFIG,
    )


def _authorize_claim(index_store, lease_expires_at: str) -> None:
    index_store.authorization_mirror.apply_event(
        {
            "sequence": 1,
            "event_type": "claim",
            "job_id": "job-1",
            "owner_id": "user-1",
            "claim_generation": 1,
            "claim_id": "claim-1",
            "lease_expires_at": lease_expires_at,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def test_stage2_rejects_expired_lease(indexing_service, index_store):
    """RAG từ chối ghi khi authorization mirror ghi nhận lease hết hạn."""
    chunks = [_create_valid_chunk()]

    expired_lease = (
        datetime.now(timezone.utc) - timedelta(minutes=5)
    ).isoformat()

    _authorize_claim(index_store, expired_lease)

    with pytest.raises(PermissionError, match="lease has expired"):
        indexing_service.index_chunks(
            chunks=chunks,
            generation_id=_GENERATION_ID,
            job_id="job-1",
            owner_id="user-1",
            claim_generation=1,
            claim_id="claim-1",
        )


def test_stage2_accepts_valid_lease(indexing_service, index_store):
    """RAG chấp nhận ghi khi authorization mirror ghi nhận lease còn hạn."""
    chunks = [_create_valid_chunk()]

    valid_lease = (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    ).isoformat()

    _authorize_claim(index_store, valid_lease)

    result = indexing_service.index_chunks(
        chunks=chunks,
        generation_id=_GENERATION_ID,
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
    )

    assert len(result) == 1
    assert result[0].chunk_id == chunks[0].chunk_id