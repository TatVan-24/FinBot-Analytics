
import re
from typing import Any

from rag.ingestion.identity import generate_block_id
from rag.ingestion.schemas import ParsedBlock


class TextParseError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


HEADING_PATTERN = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
LIST_PATTERN = re.compile(r"^\s{0,3}(?:[-+*]|\d+[.)])\s+")
FENCE_PATTERN = re.compile(r"^ {0,3}(```+|~~~+)")
TABLE_SEPARATOR_PATTERN = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$"
)
THEMATIC_BREAK_PATTERN = re.compile(r"^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$")


def _is_table_start(lines: list[str], index: int) -> bool:
    return (
        index + 1 < len(lines)
        and "|" in lines[index]
        and TABLE_SEPARATOR_PATTERN.match(lines[index + 1]) is not None
    )


def _is_block_start(lines: list[str], index: int) -> bool:
    line = lines[index]

    return any(
        (
            HEADING_PATTERN.match(line),
            FENCE_PATTERN.match(line),
            LIST_PATTERN.match(line),
            _is_table_start(lines, index),
            line.lstrip().startswith(">"),
            THEMATIC_BREAK_PATTERN.match(line),
        )
    )


def _heading_role(level: int) -> str:
    if level == 1:
        return "title"
    if level == 2:
        return "chapter"
    if level == 3:
        return "section"
    return "subsection"


def parse_text(
    content: bytes,
    document_id: str,
    file_format: str = "txt",
) -> list[ParsedBlock]:
    if not content:
        raise TextParseError("EMPTY_FILE", "File content is empty.")

    normalized_format = file_format.lower().lstrip(".")

    if normalized_format not in {"txt", "md", "markdown"}:
        raise TextParseError(
            "UNSUPPORTED_FORMAT",
            f"Unsupported text format: {file_format}",
        )

    if not document_id:
        raise TextParseError("INVALID_DOCUMENT_ID", "document_id is required.")

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TextParseError(
            "INVALID_ENCODING",
            "File must use UTF-8 encoding.",
        ) from exc

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if not text.strip():
        raise TextParseError("EMPTY_TEXT", "File contains no readable text.")

    source_type = (
        "markdown" if normalized_format in {"md", "markdown"} else "txt"
    )

    lines = text.split("\n")
    blocks: list[ParsedBlock] = []
    heading_stack: list[dict[str, Any]] = []

    def add_block(
        start: int,
        end: int,
        block_type: str,
        block_text: str,
        heading_path: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not block_text.strip():
            return

        locator = {
            "type": source_type,
            "start_line": start + 1,
            "end_line": end + 1,
        }

        block_index = len(blocks) + 1
        block_id = generate_block_id(
            document_id=document_id,
            content=block_text,
            locator=locator,
        )

        blocks.append(
            ParsedBlock(
                schema_version="1.0",
                document_id=document_id,
                block_id=block_id,
                source_type=source_type,
                block_index=block_index,
                source_order=block_index,
                block_type=block_type,
                text=block_text,
                heading_path=list(heading_path or []),
                locator=locator,
                metadata=metadata or {},
            )
        )

    index = 0

    while index < len(lines):
        line = lines[index]

        if not line.strip():
            index += 1
            continue

        # TXT: only split by blank lines into paragraphs.
        if source_type == "txt":
            start = index

            while index < len(lines) and lines[index].strip():
                index += 1

            add_block(
                start,
                index - 1,
                "paragraph",
                "\n".join(lines[start:index]).strip(),
            )
            continue

        # Markdown heading.
        heading_match = HEADING_PATTERN.match(line)

        if heading_match:
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()

            heading_stack = [
                item for item in heading_stack
                if item["level"] < level
            ]

            current_heading = {
                "level": level,
                "role": _heading_role(level),
                "text": heading_text,
            }

            heading_stack.append(current_heading)

            add_block(
                index,
                index,
                "heading",
                line.strip(),
                heading_path=heading_stack,
                metadata={"heading_level": level},
            )

            index += 1
            continue

        # Fenced code block. Locator includes opening and closing fences.
        fence_match = FENCE_PATTERN.match(line)

        if fence_match:
            start = index
            fence = fence_match.group(1)
            fence_char = fence[0]
            index += 1

            while index < len(lines):
                closing = re.match(
                    rf"^ {{0,3}}{re.escape(fence_char)}{{{len(fence)},}}",
                    lines[index],
                )
                if closing:
                    index += 1
                    break
                index += 1

            code_text = "\n".join(lines[start:index]).strip("\n")

            add_block(
                start,
                index - 1,
                "code_block",
                code_text,
                heading_stack,
                {"fenced": True},
            )
            continue

        # Markdown table: header, separator, and data rows.
        if _is_table_start(lines, index):
            start = index
            index += 2

            while index < len(lines) and lines[index].strip() and "|" in lines[index]:
                index += 1

            add_block(
                start,
                index - 1,
                "table",
                "\n".join(lines[start:index]).strip(),
                heading_stack,
            )
            continue

        # Consecutive list items.
        if LIST_PATTERN.match(line):
            start = index

            while index < len(lines) and LIST_PATTERN.match(lines[index]):
                index += 1

            add_block(
                start,
                index - 1,
                "list_item",
                "\n".join(lines[start:index]).strip(),
                heading_stack,
            )
            continue

        # Consecutive blockquote lines.
        if line.lstrip().startswith(">"):
            start = index

            while (
                index < len(lines)
                and lines[index].lstrip().startswith(">")
            ):
                index += 1

            add_block(
                start,
                index - 1,
                "blockquote",
                "\n".join(lines[start:index]).strip(),
                heading_stack,
            )
            continue

        # Horizontal rule.
        if THEMATIC_BREAK_PATTERN.match(line):
            add_block(
                index,
                index,
                "thematic_break",
                line.strip(),
                heading_stack,
            )
            index += 1
            continue

        # Regular Markdown paragraph.
        start = index
        index += 1

        while (
            index < len(lines)
            and lines[index].strip()
            and not _is_block_start(lines, index)
        ):
            index += 1

        add_block(
            start,
            index - 1,
            "paragraph",
            "\n".join(lines[start:index]).strip(),
            heading_stack,
        )

    return blocks
