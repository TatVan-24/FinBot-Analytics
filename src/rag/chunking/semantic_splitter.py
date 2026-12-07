
from dataclasses import dataclass
from typing import Any

from rag.chunking.tokenizer import TokenCounter
from rag.ingestion.schemas import ParsedBlock


@dataclass(frozen=True)
class SemanticFragment:
    text: str
    source_block_id: str
    block_type: str
    source_type: str
    locator: dict[str, Any]
    heading_path: list[dict[str, Any]]


class SemanticSplitter:
    """Split oversized ParsedBlocks while preserving semantic boundaries."""

    def __init__(
        self,
        tokenizer: TokenCounter,
        max_tokens: int,
    ):
        if max_tokens < 1:
            raise ValueError("max_tokens must be positive.")

        self.tokenizer = tokenizer
        self.max_tokens = max_tokens

    def split(self, block: ParsedBlock) -> list[SemanticFragment]:
        text = block.text.strip()

        if not text:
            return []

        units = self._semantic_units(block.block_type, text)
        fragments: list[str] = []
        current_units: list[str] = []

        for unit in units:
            if self.tokenizer.count_tokens(unit) > self.max_tokens:
                if current_units:
                    fragments.append(self._join_units(current_units))
                    current_units = []

                if block.block_type == "table":
                    fragments.extend(self._token_split_table_unit(unit))
                else:
                    fragments.extend(self._token_split(unit))

                continue

            candidate = self._join_units(current_units + [unit])

            if (
                current_units
                and self.tokenizer.count_tokens(candidate) > self.max_tokens
            ):
                fragments.append(self._join_units(current_units))
                current_units = [unit]
            else:
                current_units.append(unit)

        if current_units:
            fragments.append(self._join_units(current_units))

        return [
            SemanticFragment(
                text=fragment,
                source_block_id=block.block_id,
                block_type=block.block_type,
                source_type=block.source_type,
                locator=dict(block.locator),
                heading_path=list(block.heading_path),
            )
            for fragment in fragments
            if fragment.strip()
        ]

    def _semantic_units(self, block_type: str, text: str) -> list[str]:
        if block_type in {"paragraph", "blockquote"}:
            return self._split_sentences(text)

        if block_type in {"list_item", "code_block"}:
            return self._split_lines(text)

        if block_type == "table":
            return self._split_table(text)

        return [text]

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        import re

        units = re.split(r"(?<=[.!?])\s+", text.strip())
        return [unit.strip() for unit in units if unit.strip()]

    @staticmethod
    def _split_lines(text: str) -> list[str]:
        return [line.strip() for line in text.splitlines() if line.strip()]

    @staticmethod
    def _split_table(text: str) -> list[str]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]

        if len(lines) <= 2:
            return [text]

        header = lines[0]
        separator = lines[1]

        return [
            f"{header}\n{separator}\n{row}"
            for row in lines[2:]
        ]

    @staticmethod
    def _join_units(units: list[str]) -> str:
        return "\n".join(units)

    def _token_split(self, text: str) -> list[str]:
        token_ids = self.tokenizer.encode(text)
        fragments = []

        for start in range(0, len(token_ids), self.max_tokens):
            token_slice = token_ids[start:start + self.max_tokens]
            fragment = self.tokenizer.decode(token_slice)

            if fragment.strip():
                fragments.append(fragment)

        return fragments

    def _token_split_table_unit(self, unit: str) -> list[str]:
        lines = unit.splitlines()

        if len(lines) < 3:
            return self._token_split(unit)

        header = lines[0]
        separator = lines[1]
        row = "\n".join(lines[2:])

        prefix = f"{header}\n{separator}\n"
        available_tokens = (
            self.max_tokens - self.tokenizer.count_tokens(prefix)
        )

        if available_tokens < 1:
            raise ValueError(
                "Table header and separator exceed max_tokens."
            )

        token_ids = self.tokenizer.encode(row)
        fragments = []

        start = 0

        while start < len(token_ids):
            end = min(start + available_tokens, len(token_ids))

            while end > start:
                candidate = prefix + self.tokenizer.decode(
                    token_ids[start:end]
                )

                if self.tokenizer.count_tokens(candidate) <= self.max_tokens:
                    fragments.append(candidate)
                    break

                end -= 1

            if end == start:
                raise ValueError("Unable to split oversized table row.")

            start = end

        return fragments

    def split_atomic(self, block: ParsedBlock) -> list[SemanticFragment]:
        text = block.text.strip()

        if not text:
            return []

        units = self._semantic_units(block.block_type, text)
        fragments: list[SemanticFragment] = []

        for unit in units:
            if self.tokenizer.count_tokens(unit) > self.max_tokens:
                if block.block_type == "table":
                    parts = self._token_split_table_unit(unit)
                else:
                    parts = self._token_split(unit)
            else:
                parts = [unit]

            for part in parts:
                if not part.strip():
                    continue

                fragments.append(
                    SemanticFragment(
                        text=part,
                        source_block_id=block.block_id,
                        block_type=block.block_type,
                        source_type=block.source_type,
                        locator=dict(block.locator),
                        heading_path=list(block.heading_path),
                    )
                )

        return fragments