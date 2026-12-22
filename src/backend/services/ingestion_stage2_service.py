import json
import logging
from typing import Any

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
        lease_expires_at: str,
        namespace: str = "default",
    ) -> None:
        """
        Retrieve document chunks from Backend, generate embeddings,
        and index them into RAG with fencing enforcement.

        The target generation must have status='building'.
        The active generation must never be used as the Stage 2 write target.
        """
        # 1. Retrieve chunks from Backend (Source of Truth).
        backend_chunks = self.chunk_repo.get_by_document(document_id, owner_id)
        if not backend_chunks:
            raise ValueError(f"No chunks found for document {document_id}")

        # 2. Resolve the build target (never use the active generation).
        build_target = self.namespace_repo.get_building_generation(namespace)
        if not build_target:
            raise ValueError(
                f"No building generation found for namespace '{namespace}'."
            )

        generation_id = build_target["id"]

        # 3. Map Backend chunk dictionaries to RAG Chunk objects.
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
                chunker_strategy=metadata.get("chunker_strategy", "structure_aware"),
                chunker_config=metadata.get("chunker_config", {}),
            )
            rag_chunks.append(rag_chunk)

        # 4. Index chunks into the resolved build target generation.
        logger.info(
            "Indexing %s chunks into build target generation %s",
            len(rag_chunks),
            generation_id,
        )
        self.indexing_service.index_chunks(
            chunks=rag_chunks,
            generation_id=generation_id,
            lease_expires_at=lease_expires_at,
        )
        logger.info("Successfully indexed document %s", document_id)