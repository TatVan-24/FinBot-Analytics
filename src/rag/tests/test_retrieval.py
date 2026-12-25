
import pytest

from rag.chunking.identity import generate_chunk_id
from rag.chunking.schemas import Chunk
from rag.embedding.schemas import EmbeddedChunk, EmbeddingResponse
from rag.embedding.service import EmbeddingService
from rag.indexing import SQLiteIndexStore
from rag.retrieval import RetrievalService


DEFAULT_GENERATION_ID = "gen-001"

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

class FakeProvider:
    def __init__(self, vector=None, model="test-model"):
        self.vector = vector or [1.0, 0.0]
        self.model = model
        self.calls = 0

    def embed(self, texts, input_type):
        self.calls += 1

        return EmbeddingResponse(
            provider="fake",
            model=self.model,
            dimension=len(self.vector),
            embeddings=[self.vector for _ in texts],
        )


def make_chunk(document_id, index, text):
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


def index_vector(
    store,
    chunk,
    vector,
    model="test-model",
    generation_id=DEFAULT_GENERATION_ID,
):
    if store.generations.get_generation(generation_id) is None:
        create_generation(
            store,
            generation_id=generation_id,
            model=model,
            dimension=len(vector),
        )
    claim = authorize_test_claim(store)
    store.upsert_many(
        [chunk],
        [
            EmbeddedChunk(
                chunk_id=chunk.chunk_id,
                vector=vector,
                model=model,
                dimension=len(vector),
            )
        ],
        generation_id=generation_id,
        **claim,
    )


def test_search_returns_cosine_ranking_within_scope(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")

    chunks = [
        make_chunk("doc-1", 1, "best match"),
        make_chunk("doc-1", 2, "second match"),
        make_chunk("doc-2", 1, "outside scope"),
    ]

    index_vector(store, chunks[0], [1.0, 0.0])
    index_vector(store, chunks[1], [0.0, 1.0])
    index_vector(store, chunks[2], [0.99, 0.01])

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    results = store.search(
        query_vector=[1.0, 0.0],
        document_ids=["doc-1"],
        model="test-model",
        dimension=2,
        generation_id=DEFAULT_GENERATION_ID,
        top_k=10,
    )

    assert len(results) == 2
    assert results[0].chunk_id == chunks[0].chunk_id
    assert results[0].score == pytest.approx(1.0)
    assert results[1].score == pytest.approx(0.0)
    assert all(result.document_id == "doc-1" for result in results)


def test_search_empty_document_ids_returns_empty(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    results = store.search(
        query_vector=[1.0, 0.0],
        document_ids=[],
        model="test-model",
        dimension=2,
        generation_id=DEFAULT_GENERATION_ID,
    )

    assert results == []


def test_search_filters_by_model_and_dimension(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    chunk = make_chunk("doc-1", 1, "different model")

    index_vector(
        store,
        chunk,
        [1.0, 0.0],
        model="model-a",
    )

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    results = store.search(
        query_vector=[1.0, 0.0],
        document_ids=["doc-1"],
        model="model-b",
        dimension=2,
        generation_id=DEFAULT_GENERATION_ID,
    )

    assert results == []


def test_search_rejects_invalid_query_vector(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    with pytest.raises(ValueError, match="dimension"):
        store.search(
            query_vector=[1.0],
            document_ids=["doc-1"],
            model="test-model",
            dimension=2,
            generation_id=DEFAULT_GENERATION_ID,
        )

    with pytest.raises(ValueError, match="zero"):
        store.search(
            query_vector=[0.0, 0.0],
            document_ids=["doc-1"],
            model="test-model",
            dimension=2,
            generation_id=DEFAULT_GENERATION_ID,
        )

    with pytest.raises(ValueError, match="invalid values"):
        store.search(
            query_vector=[float("nan"), 0.0],
            document_ids=["doc-1"],
            model="test-model",
            dimension=2,
            generation_id=DEFAULT_GENERATION_ID,
        )


def test_search_rejects_non_positive_top_k(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")

    with pytest.raises(ValueError, match="top_k"):
        store.search(
            query_vector=[1.0, 0.0],
            document_ids=["doc-1"],
            model="test-model",
            dimension=2,
            generation_id=DEFAULT_GENERATION_ID,
            top_k=0,
        )


def test_retrieval_service_embeds_query_and_searches(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    chunk = make_chunk("doc-1", 1, "matching document")

    index_vector(store, chunk, [1.0, 0.0])

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    provider = FakeProvider(vector=[1.0, 0.0])
    embedding_service = EmbeddingService(provider)
    retrieval = RetrievalService(embedding_service, store)

    results = retrieval.retrieve(
        query="financial market",
        document_ids=["doc-1"],
        generation_id=DEFAULT_GENERATION_ID,
    )

    assert len(results) == 1
    assert results[0].chunk_id == chunk.chunk_id
    assert provider.calls == 1


def test_retrieval_skips_embedding_when_scope_is_empty(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)
    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    provider = FakeProvider()
    embedding_service = EmbeddingService(provider)
    retrieval = RetrievalService(embedding_service, store)

    results = retrieval.retrieve(
        query="financial market",
        document_ids=[],
        generation_id=DEFAULT_GENERATION_ID,
    )

    assert results == []
    assert provider.calls == 0


def test_search_is_isolated_between_generations(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    chunk = make_chunk("doc-1", 1, "same chunk")

    index_vector(
        store,
        chunk,
        [1.0, 0.0],
        model="model-a",
        generation_id="gen-001",
    )

    index_vector(
        store,
        chunk,
        [0.0, 1.0],
        model="model-b",
        generation_id="gen-002",
    )

    store.generations.seal_generation("gen-001")
    store.generations.seal_generation("gen-002")

    results_a = store.search(
        query_vector=[1.0, 0.0],
        document_ids=["doc-1"],
        model="model-a",
        dimension=2,
        generation_id="gen-001",
    )

    results_b = store.search(
        query_vector=[1.0, 0.0],
        document_ids=["doc-1"],
        model="model-b",
        dimension=2,
        generation_id="gen-002",
    )

    assert len(results_a) == 1
    assert len(results_b) == 1

    assert results_a[0].chunk_id == chunk.chunk_id
    assert results_b[0].chunk_id == chunk.chunk_id

    assert results_a[0].score == pytest.approx(1.0)
    assert results_b[0].score == pytest.approx(0.0)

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

def test_retrieval_allows_sealed_generation(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)

    chunk = make_chunk("doc-1", 1, "sealed document")
    index_vector(store, chunk, [1.0, 0.0])

    store.generations.seal_generation(DEFAULT_GENERATION_ID)

    provider = FakeProvider(vector=[1.0, 0.0])
    retrieval = RetrievalService(EmbeddingService(provider), store)

    results = retrieval.retrieve(
        query="financial market",
        document_ids=["doc-1"],
        generation_id=DEFAULT_GENERATION_ID,
    )

    assert len(results) == 1
    assert results[0].chunk_id == chunk.chunk_id
    assert provider.calls == 1

@pytest.mark.parametrize("document_ids", [["doc-1"], []])
def test_retrieval_rejects_open_generation_before_embedding(tmp_path, document_ids):
    from rag.indexing.generation import GenerationNotSealedError

    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)
    provider = FakeProvider()
    retrieval = RetrievalService(EmbeddingService(provider), store)

    with pytest.raises(GenerationNotSealedError, match="not sealed"):
        retrieval.retrieve(
            query="financial market",
            document_ids=document_ids,
            generation_id=DEFAULT_GENERATION_ID,
        )
    assert provider.calls == 0


def test_store_search_rejects_open_generation(tmp_path):
    from rag.indexing.generation import GenerationNotSealedError

    store = SQLiteIndexStore(tmp_path / "index.db")
    create_generation(store)
    with pytest.raises(GenerationNotSealedError, match="not sealed"):
        store.search(
            query_vector=[1.0, 0.0], document_ids=["doc-1"],
            model="test-model", dimension=2,
            generation_id=DEFAULT_GENERATION_ID,
        )


def test_retrieval_preserves_missing_generation_error(tmp_path):
    from rag.indexing.generation import GenerationNotFoundError

    store = SQLiteIndexStore(tmp_path / "index.db")
    provider = FakeProvider()
    retrieval = RetrievalService(EmbeddingService(provider), store)
    with pytest.raises(GenerationNotFoundError, match="not found"):
        retrieval.retrieve(
            query="financial market", document_ids=["doc-1"],
            generation_id="missing-generation",
        )
    assert provider.calls == 0

