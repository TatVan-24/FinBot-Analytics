from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from rag.chunking.identity import generate_chunk_id
from rag.chunking.schemas import Chunk
from rag.embedding.schemas import EmbeddedChunk
from rag.indexing import (
    GenerationConflictError,
    GenerationNotFoundError,
    SQLiteIndexStore,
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

def descriptor():
    return {
        "embedding": {
            "provider": "fake",
            "model": "test-model",
            "dimension": 2,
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
    }


def make_chunk():
    text = "concurrent indexing test"
    return Chunk(
        schema_version="1.0",
        chunk_id=generate_chunk_id("doc-1", 1, text),
        document_id="doc-1",
        chunk_index=1,
        text=text,
        char_count=len(text),
        token_count=5,
        source_type="text",
        source_block_ids=["block-1"],
        page_numbers=[],
        heading_context=[],
        block_types=["paragraph"],
        chunker_strategy="structure_aware",
        chunker_config={
            "max_tokens": 500,
            "overlap_tokens": 0,
            "strategy": "structure_aware",
            "encoding_name": "cl100k_base",
        },
    )


def make_embedded_chunk(chunk):
    return EmbeddedChunk(
        chunk_id=chunk.chunk_id,
        vector=[0.1, 0.2],
        model="test-model",
        dimension=2,
    )


def test_create_generation_and_get(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")

    created = store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )
    loaded = store.generations.get_generation("gen-001")

    assert created["generation_id"] == "gen-001"
    assert created["status"] == "OPEN"
    assert loaded == created


def test_create_generation_is_idempotent_for_same_operation(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")

    first = store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )
    second = store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    assert first == second
    assert first["created_at"] == second["created_at"]


def test_create_generation_is_idempotent_when_descriptor_key_order_differs(
    tmp_path,
):
    store = SQLiteIndexStore(tmp_path / "index.db")

    original = descriptor()
    reordered = {
        "index_schema_version": original["index_schema_version"],
        "chunking": {
            "config": {
                "encoding_name": "cl100k_base",
                "strategy": "structure_aware",
                "overlap_tokens": 0,
                "max_tokens": 500,
            },
            "implementation_version": "structure-aware-v1",
        },
        "embedding": {
            "dimension": 2,
            "model": "test-model",
            "provider": "fake",
        },
    }

    first = store.generations.create_generation(
        "gen-001", "operation-001", original
    )
    second = store.generations.create_generation(
        "gen-001", "operation-001", reordered
    )

    assert first == second


def test_same_operation_with_different_descriptor_conflicts(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    changed = descriptor()
    changed["embedding"]["model"] = "another-model"

    with pytest.raises(GenerationConflictError):
        store.generations.create_generation(
            "gen-001", "operation-001", changed
        )


def test_same_operation_with_different_generation_id_conflicts(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    with pytest.raises(GenerationConflictError):
        store.generations.create_generation(
            "gen-002", "operation-001", descriptor()
        )


def test_existing_generation_with_different_operation_conflicts(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    with pytest.raises(GenerationConflictError):
        store.generations.create_generation(
            "gen-001", "operation-002", descriptor()
        )


def test_seal_generation_is_idempotent(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")
    store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    first = store.generations.seal_generation("gen-001")
    second = store.generations.seal_generation("gen-001")

    assert first["status"] == "SEALED"
    assert second["status"] == "SEALED"


def test_seal_unknown_generation_raises(tmp_path):
    store = SQLiteIndexStore(tmp_path / "index.db")

    with pytest.raises(GenerationNotFoundError):
        store.generations.seal_generation("missing")


def test_concurrent_indexing_and_sealing_preserves_sealed_invariant(
    tmp_path,
):
    store = SQLiteIndexStore(tmp_path / "index.db")
    store.generations.create_generation(
        "gen-001", "operation-001", descriptor()
    )

    chunk = make_chunk()
    embedded = make_embedded_chunk(chunk)
    barrier = Barrier(2)
    claim = authorize_test_claim(store)

    def index_generation():
        barrier.wait(timeout=5)

        try:
            store.upsert_many(
                [chunk],
                [embedded],
                generation_id="gen-001",
                **claim,
            )
            return "written"
        except ValueError as exc:
            if "not open" not in str(exc).lower():
                raise
            return "rejected"

    def seal_generation():
        barrier.wait(timeout=5)
        return store.generations.seal_generation("gen-001")

    with ThreadPoolExecutor(max_workers=2) as executor:
        index_future = executor.submit(index_generation)
        seal_future = executor.submit(seal_generation)

        index_result = index_future.result(timeout=15)
        sealed_record = seal_future.result(timeout=15)

    assert sealed_record["status"] == "SEALED"
    assert index_result in {"written", "rejected"}

    # If indexing won the transaction race, its write completed before sealing.
    # If sealing won, indexing must have been rejected.
    expected_count = 1 if index_result == "written" else 0
    assert store.count("gen-001") == expected_count

    # Once SEALED, every subsequent write must be rejected.
    with pytest.raises(ValueError, match="not open"):
        store.upsert_many(
            [chunk],
            [embedded],
            generation_id="gen-001",
            **claim,
        )

    assert store.count("gen-001") == expected_count