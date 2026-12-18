
import pytest

from rag.ingestion.parsers.text_parser import (
    TextParseError,
    parse_text,
)


def parse(content: str, document_id: str = "doc-001", fmt: str = "txt"):
    return parse_text(content.encode("utf-8"), document_id, fmt)


def test_txt_is_split_into_paragraphs():
    blocks = parse("First paragraph.\n\nSecond paragraph.")

    assert len(blocks) == 2
    assert [block.block_type for block in blocks] == [
        "paragraph",
        "paragraph",
    ]
    assert blocks[0].text == "First paragraph."
    assert blocks[1].locator == {
        "type": "txt",
        "start_line": 3,
        "end_line": 3,
    }


def test_txt_without_blank_lines_remains_one_paragraph():
    blocks = parse("Line one.\nLine two.\nLine three.")

    assert len(blocks) == 1
    assert blocks[0].text == "Line one.\nLine two.\nLine three."


def test_markdown_heading_path():
    blocks = parse(
        "# Financial Report\n\n"
        "## Revenue\n\n"
        "Revenue increased by 10%.",
        fmt="md",
    )

    assert [block.block_type for block in blocks] == [
        "heading",
        "heading",
        "paragraph",
    ]

    assert blocks[2].heading_path == [
        {"level": 1, "role": "title", "text": "Financial Report"},
        {"level": 2, "role": "chapter", "text": "Revenue"},
    ]


def test_markdown_without_headings_has_empty_heading_path():
    blocks = parse("First paragraph.\n\nSecond paragraph.", fmt="md")

    assert all(block.heading_path == [] for block in blocks)


def test_markdown_list_items_are_grouped():
    blocks = parse(
        "- Revenue\n- Expenses\n- Profit",
        fmt="md",
    )

    assert len(blocks) == 1
    assert blocks[0].block_type == "list_item"
    assert blocks[0].locator["start_line"] == 1
    assert blocks[0].locator["end_line"] == 3


def test_markdown_table_is_one_native_block():
    blocks = parse(
        "| Metric | Value |\n"
        "| --- | --- |\n"
        "| Revenue | 100 |\n"
        "| Profit | 20 |",
        fmt="md",
    )

    assert len(blocks) == 1
    assert blocks[0].block_type == "table"
    assert blocks[0].locator["start_line"] == 1
    assert blocks[0].locator["end_line"] == 4


def test_markdown_code_block_includes_fences():
    blocks = parse(
        "```python\n"
        "print('hello')\n"
        "```",
        fmt="md",
    )

    assert len(blocks) == 1
    assert blocks[0].block_type == "code_block"
    assert "```python" in blocks[0].text
    assert blocks[0].locator["end_line"] == 3


def test_markdown_blockquote():
    blocks = parse("> Important note\n> Second line", fmt="md")

    assert len(blocks) == 1
    assert blocks[0].block_type == "blockquote"


def test_block_indexes_and_source_order_are_contiguous():
    blocks = parse("One.\n\nTwo.\n\nThree.")

    assert [block.block_index for block in blocks] == [1, 2, 3]
    assert [block.source_order for block in blocks] == [1, 2, 3]


def test_block_ids_are_deterministic():
    content = "# Report\n\nRevenue increased."

    first = parse(content, document_id="doc-001", fmt="md")
    second = parse(content, document_id="doc-001", fmt="md")

    assert [b.block_id for b in first] == [b.block_id for b in second]


def test_block_ids_differ_between_documents():
    first = parse("Same content", document_id="doc-001")
    second = parse("Same content", document_id="doc-002")

    assert first[0].block_id != second[0].block_id


def test_utf8_bom_is_supported():
    blocks = parse_text(
        b"\xef\xbb\xbfHello financial analysis",
        "doc-001",
        "txt",
    )

    assert blocks[0].text == "Hello financial analysis"


@pytest.mark.parametrize(
    "content, fmt, code",
    [
        (b"", "txt", "EMPTY_FILE"),
        (b"   \n  ", "txt", "EMPTY_TEXT"),
        (b"\xff\xfe", "txt", "INVALID_ENCODING"),
        (b"content", "pdf", "UNSUPPORTED_FORMAT"),
    ],
)
def test_invalid_input(content, fmt, code):
    with pytest.raises(TextParseError) as exc:
        parse_text(content, "doc-001", fmt)

    assert exc.value.code == code


def test_document_id_is_required():
    with pytest.raises(TextParseError) as exc:
        parse_text(b"content", "", "txt")

    assert exc.value.code == "INVALID_DOCUMENT_ID"
