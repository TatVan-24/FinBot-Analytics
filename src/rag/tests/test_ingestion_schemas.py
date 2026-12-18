
import pytest

from rag.ingestion.identity import generate_block_id
from rag.ingestion.schemas import ParsedBlock


def test_parsed_block_creation():
    block = ParsedBlock(
        schema_version="1.0",
        document_id="doc-001",
        block_id="abc123",
        source_type="txt",
        block_index=1,
        source_order=1,
        block_type="paragraph",
        text="Financial analysis content.",
        locator={
            "type": "txt",
            "start_line": 1,
            "end_line": 1,
        },
    )

    assert block.document_id == "doc-001"
    assert block.block_index == 1
    assert block.heading_path == []
    assert block.metadata == {}


def test_block_id_is_deterministic():
    locator = {
        "type": "txt",
        "start_line": 1,
        "end_line": 3,
    }

    first = generate_block_id(
        "doc-001", "Financial analysis", locator
    )
    second = generate_block_id(
        "doc-001", "Financial analysis", locator
    )

    assert first == second


def test_block_id_is_independent_of_dict_key_order():
    first = generate_block_id(
        "doc-001",
        "content",
        {"type": "txt", "start_line": 1, "end_line": 2},
    )
    second = generate_block_id(
        "doc-001",
        "content",
        {"end_line": 2, "start_line": 1, "type": "txt"},
    )

    assert first == second


def test_block_id_changes_when_document_changes():
    first = generate_block_id(
        "doc-001", "content", {"type": "txt", "start_line": 1}
    )
    second = generate_block_id(
        "doc-002", "content", {"type": "txt", "start_line": 1}
    )

    assert first != second


def test_block_id_changes_when_content_changes():
    first = generate_block_id(
        "doc-001", "content A", {"type": "txt", "start_line": 1}
    )
    second = generate_block_id(
        "doc-001", "content B", {"type": "txt", "start_line": 1}
    )

    assert first != second


@pytest.mark.parametrize(
    "document_id, content",
    [
        ("", "content"),
        ("doc-001", ""),
    ],
)
def test_block_id_rejects_empty_input(document_id, content):
    with pytest.raises(ValueError):
        generate_block_id(
            document_id,
            content,
            {"type": "txt", "start_line": 1},
        )
