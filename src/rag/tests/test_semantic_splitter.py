
import pytest

from rag.chunking.semantic_splitter import SemanticSplitter
from rag.chunking.tokenizer import TiktokenCounter
from rag.ingestion.schemas import ParsedBlock

class FakeTokenCounter:
    def encode(self, text: str) -> list[int]:
        return list(range(len(text.split())))

    def decode(self, token_ids) -> str:
        return " ".join(str(token_id) for token_id in token_ids)

    def count_tokens(self, text: str) -> int:
        return len(text.split())

@pytest.fixture
def tokenizer():
    return TiktokenCounter()


@pytest.fixture
def make_block():
    def factory(block_type, text):
        return ParsedBlock(
            schema_version="1.0",
            document_id="doc-001",
            block_id="block-001",
            source_type="markdown",
            block_index=1,
            source_order=1,
            block_type=block_type,
            text=text,
            heading_path=[
                {"level": 1, "role": "title", "text": "Financial Report"}
            ],
            locator={
                "type": "markdown",
                "start_line": 1,
                "end_line": 5,
            },
            metadata={},
        )

    return factory


def test_empty_block_returns_no_fragments(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=20)
    block = make_block("paragraph", "   ")

    assert splitter.split(block) == []


def test_short_paragraph_preserves_content(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=100)
    text = "Revenue increased by 15% in Q3."

    fragments = splitter.split(make_block("paragraph", text))

    assert len(fragments) == 1
    assert fragments[0].text == text


def test_paragraph_splits_by_sentence(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=12)
    text = (
        "Revenue increased significantly during the quarter. "
        "Operating expenses decreased compared with the previous quarter. "
        "Net income improved as a result."
    )

    fragments = splitter.split(make_block("paragraph", text))

    assert len(fragments) > 1
    assert all(
        tokenizer.count_tokens(fragment.text) <= 12
        for fragment in fragments
    )


def test_oversized_sentence_uses_token_fallback(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=10)
    text = " ".join(["financial"] * 100)

    fragments = splitter.split(make_block("paragraph", text))

    assert len(fragments) > 1
    assert all(
        tokenizer.count_tokens(fragment.text) <= 10
        for fragment in fragments
    )


def test_list_splits_by_line(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=10)
    text = "\n".join(
        [
            "- Revenue increased by fifteen percent.",
            "- Operating costs decreased.",
            "- Net income improved.",
        ]
    )

    fragments = splitter.split(make_block("list_item", text))

    assert len(fragments) > 1


def test_code_block_splits_by_line(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=10)
    text = "\n".join(
        [
            "revenue = calculate_revenue()",
            "expenses = calculate_expenses()",
            "profit = revenue - expenses",
        ]
    )

    fragments = splitter.split(make_block("code_block", text))

    assert len(fragments) > 1
    assert all(
        tokenizer.count_tokens(fragment.text) <= 10
        for fragment in fragments
    )


def test_table_repeats_header(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=30)

    text = "\n".join(
        [
            "| Quarter | Revenue |",
            "|---|---:|",
            "| Q1 | 100000 |",
            "| Q2 | 120000 |",
            "| Q3 | 150000 |",
        ]
    )

    fragments = splitter.split(make_block("table", text))

    assert len(fragments) > 1

    for fragment in fragments:
        assert "| Quarter | Revenue |" in fragment.text
        assert "|---|---:|" in fragment.text


def test_fragment_preserves_provenance(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=100)
    block = make_block("paragraph", "Revenue increased by 15%.")

    fragment = splitter.split(block)[0]

    assert fragment.source_block_id == block.block_id
    assert fragment.block_type == block.block_type
    assert fragment.locator == block.locator
    assert fragment.heading_path == block.heading_path


def test_unsupported_block_type_keeps_whole_text(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=100)
    text = "Custom content block."

    fragments = splitter.split(make_block("custom", text))

    assert len(fragments) == 1
    assert fragments[0].text == text

def test_oversized_table_row_preserves_header(tokenizer, make_block):
    splitter = SemanticSplitter(tokenizer, max_tokens=30)

    header = "| Metric | Description |"
    separator = "|---|---|"
    row = "| Revenue | " + "financial analysis " * 100 + "|"

    text = "\n".join([header, separator, row])

    fragments = splitter.split(make_block("table", text))

    assert len(fragments) > 1

    for fragment in fragments:
        assert header in fragment.text
        assert separator in fragment.text
        assert tokenizer.count_tokens(fragment.text) <= 30

def test_split_atomic_preserves_semantic_boundaries(make_block):
    block = make_block(
        block_type="paragraph",
        text=(
            "Revenue increased. "
            "Costs remained stable. "
            "Profit improved."
        ),
    )

    splitter = SemanticSplitter(
        tokenizer=FakeTokenCounter(),
        max_tokens=20,
    )

    fragments = splitter.split_atomic(block)

    assert [fragment.text for fragment in fragments] == [
        "Revenue increased.",
        "Costs remained stable.",
        "Profit improved.",
    ]