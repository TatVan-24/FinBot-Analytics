from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Sequence

from observability import log_event

from rag.embedding.service import EmbeddingService
from rag.indexing.generation import (
    GenerationNotFoundError,
    GenerationNotSealedError,
)
from rag.retrieval.schemas import RetrievalResult

if TYPE_CHECKING:
    from rag.indexing.store import SQLiteIndexStore


logger = logging.getLogger(__name__)


class EmbeddingCompatibilityError(ValueError):
    """The query embedding cannot be compared with the generation's vectors."""


class RetrievalService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        store: SQLiteIndexStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.store = store

    def retrieve(
        self,
        query: str,
        document_ids: Sequence[str],
        *,
        generation_id: str,
        top_k: int = 10,
    ) -> list[RetrievalResult]:
        started = time.perf_counter()
        try:
            results = self._retrieve(
                query, document_ids, generation_id=generation_id, top_k=top_k
            )
        except Exception as error:
            log_event(
                logger, logging.ERROR, "retrieval.failed", log_type="rag",
                generation_id=generation_id, error_type=type(error).__name__,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
            raise
        log_event(
            logger, logging.INFO, "retrieval.completed", log_type="rag",
            generation_id=generation_id, document_count=len(document_ids),
            top_k=top_k, result_count=len(results),
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )
        return results

    def _retrieve(
        self,
        query: str,
        document_ids: Sequence[str],
        *,
        generation_id: str,
        top_k: int = 10,
    ) -> list[RetrievalResult]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must not be empty")

        if top_k <= 0:
            raise ValueError("top_k must be positive")

        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

        generation = self.store.generations.get_generation(generation_id)
        if generation is None:
            raise GenerationNotFoundError(
                f"generation not found: {generation_id}"
            )

        if generation["status"] != "SEALED":
            raise GenerationNotSealedError(
                f"generation is not sealed: {generation_id}"
            )

        if not document_ids:
            return []

        query_response = self.embedding_service.embed(
            [query],
            input_type="query",
        )

        expected = (generation.get("compatibility") or {}).get("embedding")
        if expected is not None:
            actual = {
                "provider": query_response.provider,
                "model": query_response.model,
                "dimension": query_response.dimension,
            }
            if actual != expected:
                raise EmbeddingCompatibilityError(
                    f"query embedding {actual} does not match generation {expected}"
                )

        return self.store.search(
            query_vector=query_response.embeddings[0],
            document_ids=document_ids,
            model=query_response.model,
            dimension=query_response.dimension,
            generation_id=generation_id,
            top_k=top_k,
        )
