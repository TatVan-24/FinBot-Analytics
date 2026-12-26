"""Text-layer PDF parsing: one block per physical page. No OCR."""

import io

from pypdf import PdfReader

from rag.ingestion.identity import generate_block_id
from rag.ingestion.parsers.text_parser import TextParseError
from rag.ingestion.schemas import ParsedBlock


class PdfParseError(TextParseError):
    """Permanent failure: retrying the same bytes cannot succeed."""


def parse_pdf(content: bytes, document_id: str) -> list[ParsedBlock]:
    if not document_id:
        raise PdfParseError("INVALID_DOCUMENT_ID", "document_id is required.")

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise PdfParseError("ENCRYPTED_PDF", "Encrypted PDF files are not supported.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except PdfParseError:
        raise
    except Exception as exc:  # pypdf raises many unrelated types on bad input
        raise PdfParseError("INVALID_PDF", "PDF file is damaged or unreadable.") from exc

    blocks: list[ParsedBlock] = []
    for number, raw in enumerate(pages, start=1):
        # Drop NULs and unpaired surrogates, which cannot be stored or embedded.
        text = raw.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8").strip()
        if not text:
            continue
        locator = {"type": "pdf", "page": number}
        blocks.append(
            ParsedBlock(
                schema_version="1.0",
                document_id=document_id,
                block_id=generate_block_id(document_id, text, locator),
                source_type="pdf",
                block_index=len(blocks) + 1,
                source_order=len(blocks) + 1,
                block_type="paragraph",
                text=text,
                locator=locator,
            )
        )

    if not blocks:
        raise PdfParseError(
            "NO_EXTRACTABLE_TEXT",
            "PDF has no extractable text (scanned PDFs are not supported).",
        )
    return blocks
