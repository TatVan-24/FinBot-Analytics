import json
from typing import Any

from core.config import get_settings
from core.exceptions import AppException
from rag.indexing.generation import (
    GenerationNotFoundError,
    GenerationNotSealedError,
)
from rag.retrieval.service import (
    EmbeddingCompatibilityError,
    RetrievalService as RAGRetrievalService,
)
from repositories.chunk_repository import ChunkRepository
from repositories.document_repository import DocumentRepository
from repositories.rag_namespace_repository import RagNamespaceRepository


class RetrievalService:
    """Backend orchestration for scoped retrieval and citation hydration."""

    def __init__(
        self,
        document_repo: DocumentRepository,
        namespace_repo: RagNamespaceRepository,
        chunk_repo: ChunkRepository,
        rag_retrieval_service: RAGRetrievalService,
        namespace: str = "default",
    ) -> None:
        self.document_repo = document_repo
        self.namespace_repo = namespace_repo
        self.chunk_repo = chunk_repo
        self.rag_retrieval_service = rag_retrieval_service
        self.namespace = namespace
        self.settings = get_settings()

    def resolve_scope(
        self,
        owner_id: str,
        attachments: list[str] | None,
    ) -> list[str]:
        """Resolve workspace or explicit attachment scope."""

        if not attachments:
            documents = self.document_repo.list(
                owner_id=owner_id,
                status="ready",
            )
            return list(
                dict.fromkeys(document["id"] for document in documents)
            )

        allowed_ids: list[str] = []

        for document_id in dict.fromkeys(attachments):
            document = self.document_repo.get_by_id(
                document_id,
                owner_id,
            )

            if document is not None and document["status"] == "ready":
                allowed_ids.append(document_id)

        return allowed_ids

    @staticmethod
    def _parse_metadata(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value

        if not isinstance(value, str):
            return {}

        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}

        return parsed if isinstance(parsed, dict) else {}

    def retrieve(
        self,
        query: str,
        owner_id: str,
        attachments: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return self.retrieve_with_generation(query, owner_id, attachments)[1]

    def retrieve_with_generation(
        self,
        query: str,
        owner_id: str,
        attachments: list[str] | None = None,
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """Return the generation searched (None if not searched) and citations."""
        if not isinstance(query, str) or not query.strip():
            raise AppException(
                422,
                "INVALID_RETRIEVAL_QUERY",
                "Query must not be empty.",
            )

        top_k = self.settings.retrieval_top_k

        if top_k <= 0:
            raise AppException(
                500,
                "INVALID_RETRIEVAL_CONFIGURATION",
                "Retrieval top_k must be positive.",
            )

        allowed_document_ids = self.resolve_scope(
            owner_id,
            attachments,
        )

        # Must happen before active-generation lookup and RAG invocation.
        if not allowed_document_ids:
            return None, []

        active_generation = self.namespace_repo.get_active_generation(
            self.namespace,
        )

        if active_generation is None:
            raise AppException(
                409,
                "NO_ACTIVE_GENERATION",
                "No active generation available for retrieval.",
            )

        generation_id = active_generation["id"]

        try:
            rag_results = self.rag_retrieval_service.retrieve(
                query=query,
                document_ids=allowed_document_ids,
                generation_id=generation_id,
                top_k=top_k,
            )
        except EmbeddingCompatibilityError as exc:
            raise AppException(
                409,
                "EMBEDDING_GENERATION_MISMATCH",
                "The query embedding model does not match the active generation.",
            ) from exc
        except (GenerationNotFoundError, GenerationNotSealedError) as exc:
            raise AppException(
                409,
                "RAG_GENERATION_NOT_SYNCHRONIZED",
                "The active Backend generation is missing or not sealed in the RAG index.",
            ) from exc

        if not rag_results:
            return generation_id, []

        chunk_ids = list(
            dict.fromkeys(result.chunk_id for result in rag_results)
        )

        lookup = self.chunk_repo.lookup_by_ids(
            chunk_ids=chunk_ids,
            owner_id=owner_id,
            allowed_document_ids=allowed_document_ids,
        )

        chunks_by_id = {
            chunk["id"]: chunk
            for chunk in lookup.chunks
        }

        citations: list[dict[str, Any]] = []

        for result in rag_results:
            chunk = chunks_by_id.get(result.chunk_id)

            if chunk is None:
                continue

            # RAG identity must match the Backend source of truth.
            if chunk["document_id"] != result.document_id:
                continue

            if chunk["chunk_index"] != result.chunk_index:
                continue

            citations.append(
                {
                    "chunk_id": chunk["id"],
                    "document_id": chunk["document_id"],
                    "chunk_index": chunk["chunk_index"],
                    "score": result.score,
                    "text": chunk["content"],
                    "metadata": self._parse_metadata(
                        chunk.get("metadata_json")
                    ),
                }
            )

        return generation_id, citations
