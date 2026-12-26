
import json
from typing import Any

from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryResult,
    utc_now_iso,
)
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.ingestion_stage1_repository import (
    IngestionStage1Repository,
)
from rag.chunking.schemas import Chunk
from rag.chunking.structure_aware import StructureAwareChunker
from rag.chunking.tokenizer import create_default_token_counter
from rag.ingestion.parsers.pdf_parser import parse_pdf
from rag.ingestion.parsers.text_parser import parse_text
from storage.local_file_storage import LocalFileStorage


def chunk_to_persistence_record(
    chunk: Chunk,
    owner_id: str,
    created_at: str,
) -> dict[str, Any]:
    """Map a RAG Chunk to the Backend-owned chunks table contract."""
    metadata = {
        "schema_version": chunk.schema_version,
        "char_count": chunk.char_count,
        "token_count": chunk.token_count,
        "source_type": chunk.source_type,
        "source_block_ids": chunk.source_block_ids,
        "page_numbers": chunk.page_numbers,
        "heading_context": chunk.heading_context,
        "block_types": chunk.block_types,
        "chunker_strategy": chunk.chunker_strategy,
        "chunker_config": chunk.chunker_config,
    }

    return {
        "id": chunk.chunk_id,
        "owner_id": owner_id,
        "document_id": chunk.document_id,
        "chunk_index": chunk.chunk_index,
        "content": chunk.text,
        "metadata_json": json.dumps(
            metadata,
            ensure_ascii=False,
            sort_keys=True,
        ),
        "token_count": chunk.token_count,
        "created_at": created_at,
    }


class Stage1IngestionService:
    """Orchestrate Stage 1 without owning worker or job lifecycle."""

    def __init__(
        self,
        job_repository: IngestionJobRepository | None = None,
        document_repository: DocumentRepository | None = None,
        stage1_repository: IngestionStage1Repository | None = None,
        storage: LocalFileStorage | None = None,
        chunker: StructureAwareChunker | None = None,
    ):
        self.job_repository = (
            job_repository or IngestionJobRepository()
        )
        self.document_repository = (
            document_repository or DocumentRepository()
        )
        self.stage1_repository = (
            stage1_repository or IngestionStage1Repository()
        )
        self.storage = storage or LocalFileStorage()
        self.chunker = chunker or StructureAwareChunker(
            create_default_token_counter()
        )

    def process_claim(
        self,
        *,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult:
        """
        Parse, chunk, and persist Stage 1 for an already-claimed job.

        Claim and admission access are validated before reading the source.
        The Stage 1 repository validates them again inside its commit
        transaction.
        """
        claim_result = self.job_repository.validate_claim(
            job_id=job_id,
            owner_id=owner_id,
            claim_generation=claim_generation,
            claim_id=claim_id,
            now=now,
        )

        if claim_result.status != DocumentWriteStatus.VALIDATED:
            return claim_result

        job = claim_result.data
        document = self.document_repository.get_by_id(
            job["document_id"],
            owner_id,
        )

        if document is None:
            return RepositoryResult(
                status=DocumentWriteStatus.DOCUMENT_NOT_FOUND,
            )

        file_extension = document["file_extension"].lower()
        content = self.storage.read(document["storage_key"])

        if file_extension == "pdf":
            blocks = parse_pdf(content=content, document_id=document["id"])
        else:
            blocks = parse_text(
                content=content,
                document_id=document["id"],
                file_format=file_extension,
            )
        chunks = self.chunker.chunk(blocks)

        created_at = utc_now_iso()
        records = [
            chunk_to_persistence_record(
                chunk=chunk,
                owner_id=owner_id,
                created_at=created_at,
            )
            for chunk in chunks
        ]

        return self.stage1_repository.complete_stage1(
            job_id=job_id,
            owner_id=owner_id,
            document_id=document["id"],
            claim_generation=claim_generation,
            claim_id=claim_id,
            chunks=records,
            now=now,
        )
