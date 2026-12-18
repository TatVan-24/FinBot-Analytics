
from rag.chunking.config import ChunkingConfig
from rag.chunking.structure_aware import StructureAwareChunker
from rag.ingestion.schemas import ParsedBlock
from rag.chunking.tokenizer import TiktokenCounter
import pytest
from rag.chunking.schemas import Chunk

class FakeTokenCounter:
    """Deterministic tokenizer for unit tests."""

    def encode(self, text: str) -> list[int]:
        return list(range(len(text.split())))

    def decode(self, token_ids) -> str:
        return " ".join(f"token{i}" for i in token_ids)

    def count_tokens(self, text: str) -> int:
        return len(self.encode(text))


def make_block(
    block_id: str,
    block_type: str,
    text: str,
    source_order: int,
    heading_path: list[dict] | None = None,
    source_type: str = "markdown",
    document_id: str = "doc-001",
    schema_version: str = "1.0",
) -> ParsedBlock:
    return ParsedBlock(
        schema_version=schema_version,
        document_id=document_id,
        block_id=block_id,
        source_type=source_type,
        block_index=source_order,
        source_order=source_order,
        block_type=block_type,
        text=text,
        heading_path=heading_path or [],
        locator={"start_line": source_order, "end_line": source_order},
        metadata={},
    )


def make_chunker(max_tokens: int = 20) -> StructureAwareChunker:
    return StructureAwareChunker(
        tokenizer=FakeTokenCounter(),
        config=ChunkingConfig(
            max_tokens=max_tokens,
            overlap_tokens=0,
        ),
    )


def test_heading_only_buffer_is_attached_to_first_body():
    h1_path = [{"level": 1, "text": "Company"}]
    h2_path = [
        {"level": 1, "text": "Company"},
        {"level": 2, "text": "Revenue"},
    ]

    blocks = [
        make_block("h1", "heading", "Company", 1, h1_path),
        make_block("h2", "heading", "Revenue", 2, h2_path),
        make_block("p1", "paragraph", "Revenue increased steadily.", 3, h2_path),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].text == (
        "Company\n\nRevenue\n\nRevenue increased steadily."
    )
    assert chunks[0].heading_context == ["Company", "Revenue"]
    assert chunks[0].source_block_ids == ["h1", "h2", "p1"]


def test_new_heading_flushes_previous_section():
    section_a = [{"level": 1, "text": "Company"}]
    section_b = [{"level": 1, "text": "Financial Results"}]

    blocks = [
        make_block("h1", "heading", "Company", 1, section_a),
        make_block("p1", "paragraph", "Revenue increased.", 2, section_a),
        make_block("h2", "heading", "Financial Results", 3, section_b),
        make_block("p2", "paragraph", "Profit declined.", 4, section_b),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 2

    assert chunks[0].text == "Company\n\nRevenue increased."
    assert chunks[0].heading_context == ["Company"]

    assert chunks[1].text == "Financial Results\n\nProfit declined."
    assert chunks[1].heading_context == ["Financial Results"]

    assert "h2" not in chunks[0].source_block_ids
    assert "h1" not in chunks[1].source_block_ids


def test_blocks_are_grouped_within_token_budget():
    blocks = [
        make_block("p1", "paragraph", "alpha beta gamma", 1),
        make_block("p2", "paragraph", "delta epsilon zeta", 2),
        make_block("p3", "paragraph", "eta theta iota", 3),
    ]

    max_tokens = 6
    chunks = make_chunker(max_tokens=max_tokens).chunk(blocks)

    assert len(chunks) == 2

    assert chunks[0].text == (
        "alpha beta gamma\n\ndelta epsilon zeta"
    )
    assert chunks[1].text == "eta theta iota"

    tokenizer = FakeTokenCounter()
    for chunk in chunks:
        assert tokenizer.count_tokens(chunk.text) <= max_tokens


def test_chunk_preserves_source_provenance():
    heading_path = [
        {"level": 1, "text": "Market Overview"},
    ]

    blocks = [
        make_block(
            "h1",
            "heading",
            "Market Overview",
            1,
            heading_path,
        ),
        make_block(
            "p1",
            "paragraph",
            "The market grew.",
            2,
            heading_path,
        ),
        make_block(
            "p2",
            "paragraph",
            "Demand remained strong.",
            3,
            heading_path,
        ),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1

    chunk = chunks[0]

    assert chunk.source_type == "markdown"
    assert chunk.source_block_ids == ["h1", "p1", "p2"]
    assert chunk.heading_context == ["Market Overview"]
    assert chunk.block_types == ["heading", "paragraph"]
    assert chunk.page_numbers == []

def test_heading_is_repeated_across_chunks_in_same_section():
    heading_path = [
        {"level": 1, "text": "Financial Results"},
    ]

    blocks = [
        make_block(
            "h1", "heading", "Financial Results", 1, heading_path
        ),
        make_block(
            "p1", "paragraph", "alpha beta gamma", 2, heading_path
        ),
        make_block(
            "p2", "paragraph", "delta epsilon zeta", 3, heading_path
        ),
    ]

    chunks = make_chunker(max_tokens=5).chunk(blocks)

    assert len(chunks) == 2

    for chunk in chunks:
        assert chunk.text.startswith("Financial Results")
        assert chunk.heading_context == ["Financial Results"]
        assert "h1" in chunk.source_block_ids

def test_heading_hierarchy_preserves_parent_headings():
    h1 = [{"level": 1, "text": "Company"}]
    h2 = [
        {"level": 1, "text": "Company"},
        {"level": 2, "text": "Revenue"},
    ]

    blocks = [
        make_block("h1", "heading", "Company", 1, h1),
        make_block("h2", "heading", "Revenue", 2, h2),
        make_block("p1", "paragraph", "Revenue increased.", 3, h2),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert chunks[0].text == (
        "Company\n\nRevenue\n\nRevenue increased."
    )
    assert chunks[0].source_block_ids == ["h1", "h2", "p1"]

def test_sibling_heading_drops_previous_child_heading():
    h1 = [{"level": 1, "text": "Company"}]
    h2_revenue = [
        {"level": 1, "text": "Company"},
        {"level": 2, "text": "Revenue"},
    ]
    h2_costs = [
        {"level": 1, "text": "Company"},
        {"level": 2, "text": "Costs"},
    ]

    blocks = [
        make_block("h1", "heading", "Company", 1, h1),
        make_block("h2a", "heading", "Revenue", 2, h2_revenue),
        make_block("p1", "paragraph", "Revenue increased.", 3, h2_revenue),
        make_block("h2b", "heading", "Costs", 4, h2_costs),
        make_block("p2", "paragraph", "Costs decreased.", 5, h2_costs),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 2

    assert chunks[0].text == (
        "Company\n\nRevenue\n\nRevenue increased."
    )
    assert chunks[1].text == (
        "Company\n\nCosts\n\nCosts decreased."
    )

    assert chunks[1].heading_context == ["Company", "Costs"]
    assert "h2a" not in chunks[1].source_block_ids
    assert "h2b" in chunks[1].source_block_ids

def test_overlap_reuses_last_semantic_unit():
    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            "alpha beta. gamma delta.",
            2,
            heading_path,
        ),
        make_block(
            "p2",
            "paragraph",
            "epsilon zeta. eta theta.",
            3,
            heading_path,
        ),
    ]

    config = ChunkingConfig(max_tokens=8, overlap_tokens=2)
    chunker = StructureAwareChunker(FakeTokenCounter(), config)

    chunks = chunker.chunk(blocks)

    assert len(chunks) == 2
    assert "gamma delta." in chunks[0].text
    assert "epsilon zeta." in chunks[0].text
    assert "epsilon zeta." in chunks[1].text
    assert "eta theta." in chunks[1].text
    assert all(
        chunk.heading_context == ["Revenue"]
        for chunk in chunks
    )

def test_overlap_respects_token_budget():
    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            "alpha beta. gamma delta.",
            2,
            heading_path,
        ),
        make_block(
            "p2",
            "paragraph",
            "epsilon zeta. eta theta.",
            3,
            heading_path,
        ),
    ]

    config = ChunkingConfig(max_tokens=8, overlap_tokens=2)
    chunker = StructureAwareChunker(FakeTokenCounter(), config)

    chunks = chunker.chunk(blocks)

    for chunk in chunks:
        assert FakeTokenCounter().count_tokens(chunk.text) <= 8

def test_new_heading_resets_overlap():
    section_a = [{"level": 1, "text": "Revenue"}]
    section_b = [{"level": 1, "text": "Costs"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, section_a),
        make_block("p1", "paragraph", "alpha beta. gamma delta.", 2, section_a),
        make_block("p2", "paragraph", "epsilon zeta. eta theta.", 3, section_a),
        make_block("h2", "heading", "Costs", 4, section_b),
        make_block("p3", "paragraph", "costs increased.", 5, section_b),
    ]

    config = ChunkingConfig(max_tokens=8, overlap_tokens=2)
    chunker = StructureAwareChunker(FakeTokenCounter(), config)

    chunks = chunker.chunk(blocks)

    costs_chunk = next(
        chunk for chunk in chunks
        if "costs increased." in chunk.text
    )

    assert costs_chunk.text.startswith("Costs")
    assert "gamma delta." not in costs_chunk.text
    assert "epsilon zeta." not in costs_chunk.text

def test_oversized_semantic_unit_uses_token_suffix_for_overlap():
    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            "alpha beta gamma delta. epsilon zeta.",
            2,
            heading_path,
        ),
    ]

    config = ChunkingConfig(max_tokens=6, overlap_tokens=2)
    chunker = StructureAwareChunker(FakeTokenCounter(), config)

    chunks = chunker.chunk(blocks)

    assert len(chunks) == 2
    assert "alpha beta gamma delta." in chunks[0].text
    assert "token2 token3" in chunks[1].text
    assert FakeTokenCounter().count_tokens(chunks[1].text) <= 6

def test_all_chunks_respect_max_tokens_with_repeated_overlap():
    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            (
                "alpha beta. gamma delta. "
                "epsilon zeta. eta theta. "
                "iota kappa."
            ),
            2,
            heading_path,
        ),
    ]

    max_tokens = 5
    config = ChunkingConfig(max_tokens=max_tokens, overlap_tokens=2)
    chunker = StructureAwareChunker(FakeTokenCounter(), config)

    chunks = chunker.chunk(blocks)

    assert len(chunks) >= 3

    for chunk in chunks:
        assert FakeTokenCounter().count_tokens(chunk.text) <= max_tokens
        assert chunk.text.startswith("Revenue")

def test_heading_separator_is_included_in_token_budget():
    class SeparatorAwareTokenizer(FakeTokenCounter):
        def count_tokens(self, text: str) -> int:
            return len(text.split()) + text.count("\n\n")

    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block("p1", "paragraph", "alpha beta gamma", 2, heading_path),
    ]

    config = ChunkingConfig(max_tokens=4, overlap_tokens=0)
    chunker = StructureAwareChunker(SeparatorAwareTokenizer(), config)

    chunks = chunker.chunk(blocks)

    assert all(
        SeparatorAwareTokenizer().count_tokens(chunk.text) <= 4
        for chunk in chunks
    )

def test_real_tokenizer_respects_max_tokens_with_heading():
    tokenizer = TiktokenCounter("cl100k_base")

    heading_path = [{"level": 1, "text": "Revenue"}]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            "alpha beta gamma",
            2,
            heading_path,
        ),
    ]

    max_tokens = 4
    config = ChunkingConfig(
        max_tokens=max_tokens,
        overlap_tokens=0,
    )

    chunker = StructureAwareChunker(tokenizer, config)
    chunks = chunker.chunk(blocks)

    assert chunks

    for chunk in chunks:
        assert tokenizer.count_tokens(chunk.text) <= max_tokens

def test_real_tokenizer_respects_budget_with_semantic_overlap():
    from rag.chunking.tokenizer import TiktokenCounter

    tokenizer = TiktokenCounter("cl100k_base")
    heading_path = [{"level": 1, "text": "Revenue"}]

    sentences = [
        "Revenue increased by 12 percent.",
        "Operating costs declined by 3 percent.",
        "Net income reached 40 million dollars.",
        "Cash reserves remained stable at 25 million dollars.",
        "Debt decreased by 8 million dollars.",
    ]

    blocks = [
        make_block("h1", "heading", "Revenue", 1, heading_path),
        make_block(
            "p1",
            "paragraph",
            " ".join(sentences),
            2,
            heading_path,
        ),
    ]

    max_tokens = 24
    config = ChunkingConfig(
        max_tokens=max_tokens,
        overlap_tokens=8,
    )

    chunks = StructureAwareChunker(tokenizer, config).chunk(blocks)

    assert len(chunks) >= 2

    for chunk in chunks:
        assert tokenizer.count_tokens(chunk.text) <= max_tokens
        assert chunk.text.startswith("Revenue")

    # Verify semantic overlap between consecutive chunks.
    assert any(
        sentence in chunks[i].text
        and sentence in chunks[i + 1].text
        for i in range(len(chunks) - 1)
        for sentence in sentences
    )

def test_chunker_returns_chunk_objects():
    blocks = [
        make_block("p1", "paragraph", "alpha beta gamma", 1),
    ]

    chunks = make_chunker().chunk(blocks)

    assert len(chunks) == 1
    assert isinstance(chunks[0], Chunk)


def test_chunk_identity_is_deterministic():
    blocks = [
        make_block("p1", "paragraph", "alpha beta gamma", 1),
        make_block("p2", "paragraph", "delta epsilon zeta", 2),
    ]

    chunker = make_chunker(max_tokens=3)

    first = chunker.chunk(blocks)
    second = chunker.chunk(blocks)

    assert [chunk.chunk_id for chunk in first] == [
        chunk.chunk_id for chunk in second
    ]


def test_chunk_indexes_start_at_one():
    blocks = [
        make_block("p1", "paragraph", "alpha beta gamma", 1),
        make_block("p2", "paragraph", "delta epsilon zeta", 2),
    ]

    chunks = make_chunker(max_tokens=3).chunk(blocks)

    assert [chunk.chunk_index for chunk in chunks] == list(
        range(1, len(chunks) + 1)
    )


def test_chunk_token_count_matches_rendered_text():
    tokenizer = FakeTokenCounter()

    blocks = [
        make_block("p1", "paragraph", "alpha beta gamma", 1),
        make_block("p2", "paragraph", "delta epsilon zeta", 2),
    ]

    chunks = make_chunker(max_tokens=3).chunk(blocks)

    for chunk in chunks:
        assert chunk.token_count == tokenizer.count_tokens(chunk.text)
        assert chunk.char_count == len(chunk.text)


def test_chunker_rejects_mixed_source_types():
    blocks = [
        make_block("p1", "paragraph", "alpha beta", 1, source_type="markdown"),
        make_block("p2", "paragraph", "gamma delta", 2, source_type="txt"),
    ]

    with pytest.raises(ValueError, match="source_type"):
        make_chunker().chunk(blocks)


def test_chunker_rejects_mixed_documents():
    blocks = [
        make_block("p1", "paragraph", "alpha beta", 1),
        make_block("p2", "paragraph", "gamma delta", 2, document_id="doc-002"),
    ]

    with pytest.raises(ValueError, match="same document"):
        make_chunker().chunk(blocks)


def test_chunker_rejects_mixed_schema_versions():
    blocks = [
        make_block("p1", "paragraph", "alpha beta", 1, schema_version="1.0"),
        make_block("p2", "paragraph", "gamma delta", 2, schema_version="2.0"),
    ]

    with pytest.raises(ValueError, match="schema version"):
        make_chunker().chunk(blocks)
