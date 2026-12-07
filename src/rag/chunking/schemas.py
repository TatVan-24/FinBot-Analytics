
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
        required_strings = {
            "schema_version": self.schema_version,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "text": self.text,
            "source_type": self.source_type,
            "chunker_strategy": self.chunker_strategy,
        }

        for field_name, value in required_strings.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} cannot be empty.")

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

        if any(
            not isinstance(block_id, str) or not block_id.strip()
            for block_id in self.source_block_ids
        ):
            raise ValueError("source_block_ids contains an invalid ID.")

        if any(
            not isinstance(page, int) or isinstance(page, bool) or page < 1
            for page in self.page_numbers
        ):
            raise ValueError("page_numbers must contain positive integers.")

        if not isinstance(self.heading_context, list):
            raise TypeError("heading_context must be a list.")

        if any(
            not isinstance(heading, str) or not heading.strip()
            for heading in self.heading_context
        ):
            raise ValueError("heading_context contains an invalid heading.")

        if not isinstance(self.block_types, list) or not self.block_types:
            raise ValueError("block_types must be a non-empty list.")

        if any(
            not isinstance(block_type, str) or not block_type.strip()
            for block_type in self.block_types
        ):
            raise ValueError("block_types contains an invalid value.")

        if not isinstance(self.chunker_config, dict):
            raise TypeError("chunker_config must be a dictionary.")

        expected_id = generate_chunk_id(
            self.document_id,
            self.chunk_index,
            self.text,
        )

        if self.chunk_id != expected_id:
            raise ValueError(
                "chunk_id does not match deterministic identity."
            )
