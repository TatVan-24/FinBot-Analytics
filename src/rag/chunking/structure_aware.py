
from dataclasses import dataclass, field, replace
from typing import Any

from rag.chunking.config import ChunkingConfig
from rag.chunking.semantic_splitter import (
    SemanticFragment,
    SemanticSplitter,
)
from rag.chunking.tokenizer import TokenCounter
from rag.ingestion.schemas import ParsedBlock


@dataclass
class _ChunkBuffer:
    fragments: list[SemanticFragment] = field(default_factory=list)
    section_headings: list[SemanticFragment] = field(default_factory=list)
    heading_context: list[str] = field(default_factory=list)

    @property
    def has_body(self) -> bool:
        return any(
            fragment.block_type != "heading"
            for fragment in self.fragments
        )

    @property
    def is_empty(self) -> bool:
        return not self.fragments

    def start_next_chunk(self):
        """Keep section headings, discard the previous chunk's body."""
        self.fragments = list(self.section_headings)


class StructureAwareChunker:
    def __init__(
        self,
        tokenizer: TokenCounter,
        config: ChunkingConfig | None = None,
    ):
        self.tokenizer = tokenizer
        self.config = config or ChunkingConfig()

    def chunk(
        self,
        blocks: list[ParsedBlock],
    ) -> list[dict[str, Any]]:
        if not blocks:
            return []

        buffer = _ChunkBuffer()
        output = []

        for block in sorted(blocks, key=lambda item: item.source_order):
            if block.block_type == "heading":
                if buffer.has_body:
                    output.append(self._finalize(buffer))
                    buffer.start_next_chunk()

                self._add_heading(buffer, block)
                continue

            # Semantic splitting uses the global budget.
            # The complete rendered context is checked later.
            splitter = SemanticSplitter(
                tokenizer=self.tokenizer,
                max_tokens=self.config.max_tokens,
            )

            fragments = splitter.split_atomic(block)

            for fragment in fragments:
                self._add_fragment(buffer, fragment, output)

        if not buffer.is_empty and buffer.has_body:
            output.append(self._finalize(buffer))

        return output

    def _add_heading(self, buffer: _ChunkBuffer, block: ParsedBlock):
        heading_text = block.text.strip()
        if not heading_text:
            return

        fragment = SemanticFragment(
            text=heading_text,
            source_block_id=block.block_id,
            block_type="heading",
            source_type=block.source_type,
            locator=dict(block.locator),
            heading_path=list(block.heading_path),
        )

        path = [
            item["text"]
            for item in block.heading_path
            if item.get("text")
        ]

        retained = []
        for index, heading_text in enumerate(path[:-1]):
            if (
                index < len(buffer.section_headings)
                and buffer.section_headings[index].text == heading_text
            ):
                retained.append(buffer.section_headings[index])
            else:
                break

        buffer.section_headings = retained + [fragment]
        buffer.heading_context = path
        buffer.fragments = list(buffer.section_headings)

    def _add_fragment(
        self,
        buffer: _ChunkBuffer,
        fragment: SemanticFragment,
        output: list[dict[str, Any]],
    ):
        pending = [fragment]

        while pending:
            current = pending.pop(0)
            candidate = buffer.fragments + [current]

            if (
                self.tokenizer.count_tokens(
                    self._render_text(candidate)
                )
                <= self.config.max_tokens
            ):
                buffer.fragments.append(current)

                if current.heading_path:
                    buffer.heading_context = [
                        item["text"]
                        for item in current.heading_path
                        if item.get("text")
                    ]

                continue

            if buffer.has_body:
                overlap = self._select_overlap(buffer)

                output.append(self._finalize(buffer))
                buffer.start_next_chunk()

                overlap = self._fit_overlap(
                    overlap=overlap,
                    headings=buffer.fragments,
                    new_fragment=current,
                )

                buffer.fragments.extend(overlap)

                # Re-evaluate against the new chunk's full context.
                pending.insert(0, current)
                continue

            # The fragment cannot fit with the heading context.
            # Fall back to token-boundary splitting.
            parts = self._split_fragment_for_context(
                fragment=current,
                prefix=buffer.fragments,
            )

            pending = parts + pending

    def _split_fragment_for_context(
        self,
        fragment: SemanticFragment,
        prefix: list[SemanticFragment],
    ) -> list[SemanticFragment]:
        token_ids = self.tokenizer.encode(fragment.text)

        if not token_ids:
            return []

        parts = []
        start = 0

        while start < len(token_ids):
            end = min(
                start + self.config.max_tokens,
                len(token_ids),
            )

            fitted_part = None

            while end > start:
                text = self.tokenizer.decode(token_ids[start:end])
                candidate_fragment = replace(fragment, text=text)

                candidate = prefix + [candidate_fragment]

                if (
                    self.tokenizer.count_tokens(
                        self._render_text(candidate)
                    )
                    <= self.config.max_tokens
                ):
                    fitted_part = candidate_fragment
                    break

                end -= 1

            if fitted_part is None:
                raise ValueError(
                    "Heading context leaves insufficient token budget "
                    "for the next content token."
                )

            parts.append(fitted_part)
            start = end

        return parts

    @staticmethod
    def _render_text(fragments: list[SemanticFragment]) -> str:
        return "\n\n".join(
            fragment.text.strip()
            for fragment in fragments
            if fragment.text.strip()
        )

    def _finalize(self, buffer: _ChunkBuffer) -> dict[str, Any]:
        fragments = buffer.fragments

        return {
            "text": self._render_text(fragments),
            "source_block_ids": list(
                dict.fromkeys(
                    fragment.source_block_id
                    for fragment in fragments
                )
            ),
            "source_type": fragments[0].source_type,
            "heading_context": list(buffer.heading_context),
            "block_types": list(
                dict.fromkeys(
                    fragment.block_type
                    for fragment in fragments
                )
            ),
            "page_numbers": [],
        }

    def _select_overlap(
        self,
        buffer: _ChunkBuffer,
    ) -> list[SemanticFragment]:
        budget = self.config.overlap_tokens

        if budget == 0:
            return []

        body_fragments = [
            fragment
            for fragment in buffer.fragments
            if fragment.block_type != "heading"
        ]

        selected_reverse = []

        for fragment in reversed(body_fragments):
            candidate_reverse = selected_reverse + [fragment]
            candidate = list(reversed(candidate_reverse))
            candidate_text = self._render_text(candidate)

            if self.tokenizer.count_tokens(candidate_text) <= budget:
                selected_reverse = candidate_reverse
                continue

            if not selected_reverse:
                token_ids = self.tokenizer.encode(fragment.text)
                suffix = token_ids[-budget:]

                while suffix:
                    suffix_text = self.tokenizer.decode(suffix)

                    if (
                        self.tokenizer.count_tokens(suffix_text)
                        <= budget
                    ):
                        break

                    suffix = suffix[1:]

                if suffix:
                    selected_reverse = [
                        replace(fragment, text=suffix_text)
                    ]

            break

        return list(reversed(selected_reverse))

    def _fit_overlap(
        self,
        overlap: list[SemanticFragment],
        headings: list[SemanticFragment],
        new_fragment: SemanticFragment,
    ) -> list[SemanticFragment]:
        overlap = list(overlap)

        while overlap:
            candidate = headings + overlap + [new_fragment]

            if (
                self.tokenizer.count_tokens(
                    self._render_text(candidate)
                )
                <= self.config.max_tokens
            ):
                return overlap

            overlap.pop(0)

        return []
