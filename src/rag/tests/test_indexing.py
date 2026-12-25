import json

from rag.chunking.identity import generate_chunk_id
from rag.chunking.schemas import Chunk
from rag.embedding.schemas import EmbeddedChunk, EmbeddingResponse
from rag.embedding.service import EmbeddingService
from rag.indexing import IndexingService, SQLiteIndexStore


class FakeProvider:
    def embed(self, texts, input_type):
        return EmbeddingResponse(
            provider="fake",
            model="test-model",
            dimension=2,
            embeddings=[
                [float(index), float(index + 1)]
                for index, _ in enumerate(texts)
            ],
        )

def authorize_test_claim(store):
    mirror = store.authorization_mirror

    if mirror.get_authorization("job-test") is None:
        mirror.apply_event({
            "sequence": 1,
            "event_type": "claim",
            "job_id": "job-test",
            "owner_id": "user-1",
            "claim_generation": 1,
            "claim_id": "claim-test",
            "lease_expires_at": "2099-01-01T00:00:00+00:00",
        })

    return {
        "job_id": "job-test",
        "owner_id": "user-1",
        "claim_generation": 1,
        "claim_id": "claim-test",
    }

def make_chunk(document_id: str, index: int, text: str) -> Chunk:
    return Chunk(
        schema_version="1.0",
        chunk_id=generate_chunk_id(document_id, index, text),
        document_id=document_id,
        chunk_index=index,
        text=text,
        char_count=len(text),
        token_count=5,
        source_type="text",
        source_block_ids=[f"block-{index}"],
        page_numbers=[index],
        heading_context=["Financial Analysis"],
        block_types=["paragraph"],
        chunker_strategy="structure_aware",
        chunker_config={
            "max_tokens": 500,
            "overlap_tokens": 0,
            "strategy": "structure_aware",
            "encoding_name": "cl100k_base",
        },
    )


def test_embed_chunks_preserves_chunk_mapping():
    chunks = [
        make_chunk("doc-1", 1, "first"),
        make_chunk("doc-1", 2, "second"),
    ]

    service = EmbeddingService(FakeProvider(), batch_size=1)
    result = service.embed_chunks(chunks)

    assert [item.chunk_id for item in result] == [
        chunk.chunk_id for chunk in chunks
    ]
    assert result[0].vector == [0.0, 1.0]
    assert result[1].vector == [0.0, 1.0]
    assert all(item.model == "test-model" for item in result)


def test_indexing_persists_vectors_and_provenance(tmp_path):
    chunks = [
        make_chunk("doc-1", 1, "first"),
        make_chunk("doc-1", 2, "second"),
    ]

    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)
    embedding_service = EmbeddingService(FakeProvider())
    indexing_service = IndexingService(embedding_service, store)
    claim = authorize_test_claim(store)
    indexed = indexing_service.index_chunks(
        chunks,
        generation_id="gen-001",
        **claim,
    )

    assert store.count("gen-001") == 2

    saved = store.get("gen-001", chunks[0].chunk_id)

    assert saved is not None
    assert saved["document_id"] == "doc-1"
    assert saved["vector"] == [0.0, 1.0]
    assert saved["model"] == "test-model"
    assert saved["metadata"]["source_block_ids"] == ["block-1"]
    assert saved["metadata"]["heading_context"] == ["Financial Analysis"]


def test_same_chunk_is_isolated_between_generations(tmp_path):
    chunk = make_chunk("doc-1", 1, "first")
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store, generation_id="gen-001", model="model-a")
    create_generation(store, generation_id="gen-002", model="model-b")
    claim = authorize_test_claim(store)
    model_a = EmbeddedChunk(
        chunk_id=chunk.chunk_id,
        vector=[0.1, 0.2],
        model="model-a",
        dimension=2,
    )
    model_b = EmbeddedChunk(
        chunk_id=chunk.chunk_id,
        vector=[0.3, 0.4],
        model="model-b",
        dimension=2,
    )

    store.upsert_many(
        [chunk], [model_a], generation_id="gen-001", **claim
    )
    store.upsert_many(
        [chunk], [model_b], generation_id="gen-002", **claim,
    )

    assert store.count("gen-001") == 1
    assert store.count("gen-002") == 1
    assert store.count("gen-003") == 0

    saved_a = store.get("gen-001", chunk.chunk_id)
    saved_b = store.get("gen-002", chunk.chunk_id)

    assert saved_a["vector"] == [0.1, 0.2]
    assert saved_a["model"] == "model-a"

    assert saved_b["vector"] == [0.3, 0.4]
    assert saved_b["model"] == "model-b"


def test_store_rejects_mismatched_chunk_id(tmp_path):
    chunk = make_chunk("doc-1", 1, "first")
    store = SQLiteIndexStore(tmp_path / "index.db")
    claim = authorize_test_claim(store)

    embedded = EmbeddedChunk(
        chunk_id="wrong-id",
        vector=[0.1, 0.2],
        model="test-model",
        dimension=2,
    )

    import pytest

    with pytest.raises(ValueError, match="chunk_id"):
        store.upsert_many(
            [chunk],
            [embedded],
            generation_id="gen-001",
            **claim,
        )

    assert store.count("gen-001") == 0

def create_generation(
    store,
    generation_id="gen-001",
    operation_id=None,
    provider="fake",
    model="test-model",
    dimension=2,
):
    store.generations.create_generation(
        generation_id=generation_id,
        creation_operation_id=operation_id or f"create-{generation_id}",
        compatibility={
            "embedding": {
                "provider": provider,
                "model": model,
                "dimension": dimension,
            },
            "chunking": {
                "implementation_version": "structure-aware-v1",
                "config": {
                    "max_tokens": 500,
                    "overlap_tokens": 0,
                    "strategy": "structure_aware",
                    "encoding_name": "cl100k_base",
                },
            },
            "index_schema_version": "1",
        },
    )

import pytest


def test_indexing_rejects_sealed_generation_before_embedding(tmp_path):
    chunks = [make_chunk("doc-1", 1, "first")]
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)
    store.generations.seal_generation("gen-001")
    claim = authorize_test_claim(store)
    provider = FakeProvider()
    service = IndexingService(EmbeddingService(provider), store)

    with pytest.raises(ValueError, match="not open"):
        service.index_chunks(
            chunks,
            generation_id="gen-001",
            **claim,
        )

    assert store.count("gen-001") == 0


def test_store_rejects_write_after_generation_is_sealed(tmp_path):
    chunk = make_chunk("doc-1", 1, "first")
    store = SQLiteIndexStore(tmp_path / "index.db")
    claim = authorize_test_claim(store)
    create_generation(store)
    store.generations.seal_generation("gen-001")

    embedded = EmbeddedChunk(
        chunk_id=chunk.chunk_id,
        vector=[0.1, 0.2],
        model="test-model",
        dimension=2,
    )

    with pytest.raises(ValueError, match="not open"):
        store.upsert_many(
            [chunk],
            [embedded],
            generation_id="gen-001",
            **claim,
        )

    assert store.count("gen-001") == 0