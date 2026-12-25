import json
import logging
from typing import Any, Callable

from core.exceptions import AppException
from repositories.chunk_repository import ChunkRepository
from repositories.document_repository import DocumentRepository
from repositories.retrieval_run_repository import RetrievalRunRepository
from services.retrieval_service import RetrievalService

logger = logging.getLogger(__name__)


class RetrievalRunService:
    def __init__(
        self,
        retrieval_factory: Callable[[], RetrievalService],
        run_repo: RetrievalRunRepository | None = None,
        chunk_repo: ChunkRepository | None = None,
        document_repo: DocumentRepository | None = None,
    ) -> None:
        self.retrieval_factory = retrieval_factory
        self.run_repo = run_repo or RetrievalRunRepository()
        self.chunk_repo = chunk_repo or ChunkRepository()
        self.document_repo = document_repo or DocumentRepository()

    def record(
        self,
        *,
        owner_id: str,
        conversation_id: str,
        message_id: str,
        query: str,
        attachments: list[str],
    ) -> None:
        """Retrieve for a persisted message. Never raises to the caller."""
        run: dict[str, Any] = {
            "owner_id": owner_id,
            "conversation_id": conversation_id,
            "message_id": message_id,
        }
        try:
            generation_id, citations = (
                self.retrieval_factory().retrieve_with_generation(
                    query=query,
                    owner_id=owner_id,
                    attachments=attachments,
                )
            )
            run.update(
                status="completed",
                generation_id=generation_id,
                results=[
                    {
                        key: item[key]
                        for key in (
                            "chunk_id", "document_id", "chunk_index", "score"
                        )
                    }
                    for item in citations
                ],
            )
        except AppException as exc:
            logger.warning("Retrieval failed for message %s: %s", message_id, exc.code)
            run.update(status="failed", error_code=exc.code)
        except Exception:
            logger.exception("Retrieval failed for message %s", message_id)
            run.update(status="failed", error_code="RETRIEVAL_FAILED")

        try:
            self.run_repo.create(**run)
        except Exception:
            logger.exception("Could not record retrieval run for %s", message_id)

    def get(
        self, conversation_id: str, message_id: str, owner_id: str
    ) -> dict[str, Any]:
        run = self.run_repo.get_by_message(conversation_id, message_id, owner_id)
        if run is None:
            raise AppException(
                404, "RETRIEVAL_RUN_NOT_FOUND", "Retrieval run not found."
            )

        results = json.loads(run["results_json"])
        ready_ids = [
            document["id"]
            for document in self.document_repo.list(
                owner_id=owner_id, status="ready"
            )
        ]
        chunks = {
            chunk["id"]: chunk
            for chunk in self.chunk_repo.lookup_by_ids(
                chunk_ids=[item["chunk_id"] for item in results],
                owner_id=owner_id,
                allowed_document_ids=ready_ids,
            ).chunks
        }
        # Text comes from the source of truth, so purged documents drop out.
        citations = [
            {
                **item,
                "text": chunks[item["chunk_id"]]["content"],
                "metadata": RetrievalService._parse_metadata(
                    chunks[item["chunk_id"]].get("metadata_json")
                ),
            }
            for item in results
            if item["chunk_id"] in chunks
        ]
        return {
            "message_id": run["message_id"],
            "status": run["status"],
            "generation_id": run["generation_id"],
            "error_code": run["error_code"],
            "citations": citations,
        }
