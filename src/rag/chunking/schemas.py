
from dataclasses import dataclass
from typing import Any

from rag.chunking.identity import generate_chunk_id


@dataclass(frozen=True)
class Chunk:
    # Tier 1: Identity
    schema_version: str
    chunk_id: str
    document_id: str
    chunk_index: int

    # Tier 2: Content
    text: str
    char_count: int
    token_count: int

    # Tier 3: Provenance
    source_type: str
    source_block_ids: list[str]
    page_numbers: list[int]

    # Tier 4: Logical Context
    heading_context: list[str]
    block_types: list[str]

    # Tier 5: Reproducibility
    chunker_strategy: str
    chunker_config: dict[str, Any]

    def __post_init__(self):
        if not self.document_id:
            raise ValueError("document_id cannot be empty.")

        if self.chunk_index < 1:
            raise ValueError("chunk_index must start from 1.")

        if not self.text.strip():
            raise ValueError("chunk text cannot be empty.")

        if self.char_count != len(self.text):
            raise ValueError("char_count does not match chunk text.")

        if self.token_count < 0:
            raise ValueError("token_count cannot be negative.")

        if not self.source_block_ids:
            raise ValueError("source_block_ids cannot be empty.")

        if any(not block_id for block_id in self.source_block_ids):
            raise ValueError("source_block_ids contains an empty ID.")

        if any(page < 1 for page in self.page_numbers):
            raise ValueError("page_numbers must be positive.")

        expected_id = generate_chunk_id(
            self.document_id,
            self.chunk_index,
            self.text,
        )

        if self.chunk_id != expected_id:
            raise ValueError("chunk_id does not match deterministic identity.")
