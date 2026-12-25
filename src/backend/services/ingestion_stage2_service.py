import json
import logging
from typing import Any, Callable

from repositories.chunk_repository import ChunkRepository
from repositories.rag_namespace_repository import RagNamespaceRepository
from rag.chunking.schemas import Chunk
from rag.embedding.service import EmbeddingService
from rag.indexing.service import IndexingService

logger = logging.getLogger(__name__)


class Stage2IngestionService:
    def __init__(
        self,
        chunk_repo: ChunkRepository,
        namespace_repo: RagNamespaceRepository,
        embedding_service: EmbeddingService,
        indexing_service: IndexingService,
    ) -> None:
        self.chunk_repo = chunk_repo
        self.namespace_repo = namespace_repo
        self.embedding_service = embedding_service
        self.indexing_service = indexing_service

    def process_stage2(
        self,
        document_id: str,
        owner_id: str,
        job_id: str,
        generation_id: str,
        claim_generation: int,
        claim_id: str,
        before_write: Callable[[], Any] | None = None,
    ) -> None:
        """Index a document's chunks into the job's bound generation."""
        if not generation_id or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

        backend_chunks = self.chunk_repo.get_by_document(
            document_id, owner_id
        )
        if not backend_chunks:
            raise ValueError(f"No chunks found for document {document_id}")

        rag_chunks = []
        for row in backend_chunks:
            metadata = row.get("metadata_json", {})
            if isinstance(metadata, str):
                metadata = json.loads(metadata)

            rag_chunk = Chunk(
                schema_version=metadata.get("schema_version", "1.0"),
                chunk_id=row["id"],
                document_id=row["document_id"],
                chunk_index=row["chunk_index"],
                text=row["content"],
                char_count=len(row["content"]),
                token_count=row.get("token_count"),
                source_type=metadata.get("source_type", "txt"),
                source_block_ids=metadata.get("source_block_ids", []),
                page_numbers=metadata.get("page_numbers", []),
                heading_context=metadata.get("heading_context", []),
                block_types=metadata.get("block_types", []),
                chunker_strategy=metadata.get(
                    "chunker_strategy", "structure_aware"
                ),
                chunker_config=metadata.get("chunker_config", {}),
            )
            rag_chunks.append(rag_chunk)

        logger.info(
            "Indexing %s chunks into generation %s",
            len(rag_chunks),
            generation_id,
        )

        self.indexing_service.index_chunks(
            chunks=rag_chunks,
            generation_id=generation_id,
            job_id=job_id,
            owner_id=owner_id,
            claim_generation=claim_generation,
            claim_id=claim_id,
            **({"before_write": before_write} if before_write else {}),
        )

        logger.info(
            "Successfully indexed document %s into generation %s",
            document_id,
            generation_id,
        )