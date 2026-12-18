
import pytest

from rag.chunking.identity import generate_chunk_id
from rag.chunking.schemas import Chunk
from rag.chunking.tokenizer import count_tokens


def create_chunk(**overrides):
    values = {
        "schema_version": "1.0",
        "document_id": "doc-001",
        "chunk_index": 1,
        "text": "Financial analysis content.",
        "char_count": len("Financial analysis content."),
        "token_count": 5,
        "source_type": "txt",
        "source_block_ids": ["block-001"],
        "page_numbers": [],
        "heading_context": [],
        "block_types": ["paragraph"],
        "chunker_strategy": "fixed",
        "chunker_config": {
            "max_tokens": 512,
            "tokenizer": "cl100k_base",
        },
    }
    values.update(overrides)

    values["chunk_id"] = generate_chunk_id(
        values["document_id"],
        values["chunk_index"],
        values["text"],
    )

    return Chunk(**values)


def test_chunk_creation():
    chunk = create_chunk()

    assert chunk.document_id == "doc-001"
    assert chunk.chunk_index == 1
    assert chunk.source_block_ids == ["block-001"]


def test_chunk_id_is_deterministic():
    first = generate_chunk_id("doc-001", 1, "Revenue increased.")
    second = generate_chunk_id("doc-001", 1, "Revenue increased.")

    assert first == second


def test_chunk_id_changes_when_document_changes():
    first = generate_chunk_id("doc-001", 1, "Revenue increased.")
    second = generate_chunk_id("doc-002", 1, "Revenue increased.")

    assert first != second


def test_chunk_id_changes_when_index_changes():
    first = generate_chunk_id("doc-001", 1, "Revenue increased.")
    second = generate_chunk_id("doc-001", 2, "Revenue increased.")

    assert first != second


def test_chunk_rejects_empty_source_block_ids():
    with pytest.raises(ValueError, match="source_block_ids"):
        create_chunk(source_block_ids=[])


def test_chunk_rejects_incorrect_char_count():
    with pytest.raises(ValueError, match="char_count"):
        create_chunk(char_count=1)


def test_chunk_rejects_incorrect_chunk_id():
    with pytest.raises(ValueError, match="chunk_id"):
        Chunk(
            schema_version="1.0",
            chunk_id="invalid",
            document_id="doc-001",
            chunk_index=1,
            text="Content",
            char_count=7,
            token_count=2,
            source_type="txt",
            source_block_ids=["block-001"],
            page_numbers=[],
            heading_context=[],
            block_types=["paragraph"],
            chunker_strategy="fixed",
            chunker_config={},
        )


def test_tokenizer_counts_tokens():
    assert count_tokens("Hello world") > 0


def test_tokenizer_empty_string():
    assert count_tokens("") == 0


def test_tokenizer_rejects_invalid_encoding():
    with pytest.raises(ValueError, match="Unknown tiktoken encoding"):
        count_tokens("Hello", "invalid_encoding")
