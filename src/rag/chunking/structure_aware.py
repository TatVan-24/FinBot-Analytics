
from dataclasses import dataclass, field, replace
from typing import Any

from rag.chunking.config import ChunkingConfig
from rag.chunking.identity import generate_chunk_id
from rag.chunking.schemas import Chunk
from rag.chunking.semantic_splitter import (
    SemanticFragment,
    SemanticSplitter,
)
from rag.chunking.tokenizer import TokenCounter
from rag.ingestion.schemas import ParsedBlock

CHUNKER_IMPLEMENTATION_VERSION = "structure-aware-v1"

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

        tokenizer_encoding = getattr(tokenizer, "encoding_name", None)
        if (
            tokenizer_encoding is not None
            and tokenizer_encoding != self.config.encoding_name
        ):
            raise ValueError(
                "tokenizer encoding does not match ChunkingConfig.encoding_name"
            )

    def chunk(self, blocks: list[ParsedBlock]) -> list[Chunk]:
        if not blocks:
            return []

        document_ids = {block.document_id for block in blocks}
        schema_versions = {block.schema_version for block in blocks}
        source_types = {block.source_type for block in blocks}

        if len(document_ids) != 1:
            raise ValueError("All blocks must belong to the same document.")

        if len(schema_versions) != 1:
            raise ValueError("All blocks must use the same schema version.")

        if len(source_types) != 1:
            raise ValueError("All blocks must have the same source_type.")

        document_id = next(iter(document_ids))
        schema_version = next(iter(schema_versions))

        buffer = _ChunkBuffer()
        output: list[Chunk] = []

        for block in sorted(blocks, key=lambda item: item.source_order):
            if block.block_type == "heading":
                if buffer.has_body:
                    output.append(
                        self._finalize(
                            buffer,
                            document_id,
                            schema_version,
                            len(output) + 1,
                        )
                    )
                    buffer.start_next_chunk()

                self._add_heading(buffer, block)
                continue

            splitter = SemanticSplitter(
                tokenizer=self.tokenizer,
                max_tokens=self.config.max_tokens,
            )

            fragments = splitter.split_atomic(block)

            for fragment in fragments:
                self._add_fragment(buffer, fragment, output, document_id, schema_version)

        if not buffer.is_empty and buffer.has_body:
            output.append(
                self._finalize(
                    buffer,
                    document_id,
                    schema_version,
                    len(output) + 1,
                )
            )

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
        output: list[Chunk],
        document_id: str,
        schema_version: str,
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

                output.append(
                    self._finalize(
                        buffer,
                        document_id,
                        schema_version,
                        len(output) + 1,
                    )
                )
                buffer.start_next_chunk()

                overlap = self._fit_overlap(
                    overlap=overlap,
                    headings=buffer.fragments,
                    new_fragment=current,
                )

                buffer.fragments.extend(overlap)

                pending.insert(0, current)
                continue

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

    def _get_chunker_config(self) -> dict[str, Any]:
        config = {
            "max_tokens": self.config.max_tokens,
            "overlap_tokens": self.config.overlap_tokens,
            "strategy": self.config.strategy,
        }

        # Only record the tokenizer encoding when the implementation
        # explicitly exposes it. TokenCounter does not require this field.
        encoding_name = getattr(self.tokenizer, "encoding_name", None)

        if isinstance(encoding_name, str) and encoding_name:
            config["encoding_name"] = encoding_name

        return {
            "max_tokens": self.config.max_tokens,
            "overlap_tokens": self.config.overlap_tokens,
            "strategy": self.config.strategy,
            "encoding_name": self.config.encoding_name,
        }

    def _finalize(
        self,
        buffer: _ChunkBuffer,
        document_id: str,
        schema_version: str,
        chunk_index: int,
    ) -> Chunk:
        fragments = buffer.fragments

        if not fragments:
            raise ValueError("Cannot finalize an empty chunk.")

        source_types = {fragment.source_type for fragment in fragments}

        if len(source_types) != 1:
            raise ValueError(
                "A chunk cannot contain multiple source types."
            )

        text = self._render_text(fragments)

        if not text:
            raise ValueError("Cannot finalize a chunk with empty text.")

        source_block_ids = list(
            dict.fromkeys(
                fragment.source_block_id
                for fragment in fragments
            )
        )

        return Chunk(
            schema_version=schema_version,
            chunk_id=generate_chunk_id(
                document_id,
                chunk_index,
                text,
            ),
            document_id=document_id,
            chunk_index=chunk_index,
            text=text,
            char_count=len(text),
            token_count=self.tokenizer.count_tokens(text),
            source_type=next(iter(source_types)),
            source_block_ids=source_block_ids,
            page_numbers=[],
            heading_context=list(buffer.heading_context),
            block_types=list(
                dict.fromkeys(
                    fragment.block_type
                    for fragment in fragments
                )
            ),
            chunker_strategy=self.config.strategy,
            chunker_config=self._get_chunker_config(),
        )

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
