import logging
import time
from typing import Any, Callable, Sequence

from observability import log_event

from rag.chunking.schemas import Chunk
from rag.embedding.service import EmbeddingService
from rag.embedding.schemas import EmbeddedChunk
from rag.indexing.generation import GenerationNotFoundError
from rag.indexing.store import SQLiteIndexStore
from rag.chunking.structure_aware import CHUNKER_IMPLEMENTATION_VERSION


logger = logging.getLogger(__name__)


class IndexingService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        store: SQLiteIndexStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.store = store

    def index_chunks(
        self,
        chunks: Sequence[Chunk],
        *,
        generation_id: str,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
        before_write: Callable[[], Any] | None = None,
    ) -> list[EmbeddedChunk]:
        started = time.perf_counter()
        SQLiteIndexStore._validate_generation_id(generation_id)

        if not chunks:
            raise ValueError("chunks must not be empty")

        generation = self.store.generations.get_generation(generation_id)
        if generation is None:
            raise GenerationNotFoundError(
                f"generation not found: {generation_id}"
            )

        if generation["status"] != "OPEN":
            raise ValueError(
                f"generation is not open for indexing: {generation_id}"
            )

        compatibility = generation["compatibility"]
        embedding_contract = compatibility.get("embedding", {})
        chunking_contract = compatibility.get("chunking", {})

        if (
            chunking_contract.get("implementation_version")
            != CHUNKER_IMPLEMENTATION_VERSION
        ):
            raise ValueError(
                "chunker implementation version does not match generation"
            )        
        first_chunk = chunks[0]
        expected_chunking = {
            "implementation_version": chunking_contract.get(
                "implementation_version"
            ),
            "config": {
                **first_chunk.chunker_config,
                "strategy": first_chunk.chunker_strategy,
            },
        }

        if not expected_chunking["implementation_version"]:
            raise ValueError(
                "generation descriptor is missing chunker implementation_version"
            )

        if chunking_contract != expected_chunking:
            raise ValueError(
                "chunking contract does not match generation compatibility"
            )

        for chunk in chunks[1:]:
            if (
                chunk.chunker_strategy != first_chunk.chunker_strategy
                or chunk.chunker_config != first_chunk.chunker_config
            ):
                raise ValueError(
                    "all chunks in one indexing operation must use "
                    "the same chunking contract"
                )

        embedded_chunks = self.embedding_service.embed_chunks(chunks)

        actual_providers = {item.provider for item in embedded_chunks}
        actual_models = {item.model for item in embedded_chunks}
        actual_dimensions = {item.dimension for item in embedded_chunks}

        if len(actual_providers) != 1 or len(actual_models) != 1:
            raise ValueError("embedding provider or model changed within batch")

        if len(actual_dimensions) != 1:
            raise ValueError("embedding dimension changed within batch")

        actual_embedding = {
            "provider": next(iter(actual_providers)),
            "model": next(iter(actual_models)),
            "dimension": next(iter(actual_dimensions)),
        }

        if actual_embedding != embedding_contract:
            raise ValueError(
                "embedding provider/model/dimension does not match generation"
            )

        if before_write is not None:
            before_write()

        # upsert_many performs the final OPEN check atomically with the write.
        self.store.upsert_many(
            chunks,
            embedded_chunks,
            generation_id=generation_id,
            job_id=job_id,
            owner_id=owner_id,
            claim_generation=claim_generation,
            claim_id=claim_id,
        )
        log_event(
            logger, logging.INFO, "indexing.completed",
            generation_id=generation_id, chunk_count=len(embedded_chunks),
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )

        return embedded_chunks
