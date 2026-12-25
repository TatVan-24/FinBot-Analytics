from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

from rag.embedding.service import EmbeddingService
from rag.indexing.generation import (
    GenerationNotFoundError,
    GenerationNotSealedError,
)
from rag.retrieval.schemas import RetrievalResult

if TYPE_CHECKING:
    from rag.indexing.store import SQLiteIndexStore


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
