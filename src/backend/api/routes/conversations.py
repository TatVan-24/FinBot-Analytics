
from fastapi import APIRouter, Depends, Query

from api.dependencies.auth import get_current_user_id
from schemas.conversations.conversation import (
    ConversationCreateRequest,
    ConversationResponse,
    ConversationDetailResponse,
    ConversationListResponse,
    MessageCreateRequest,
    MessageResponse,
    MessageListResponse,
    DeleteConversationResponse,
)
from services.conversations.service import ConversationService
from core.exceptions import AppException
from repositories.chunk_repository import ChunkRepository
from repositories.conversation_repository import ConversationRepository
from repositories.document_repository import DocumentRepository
from repositories.rag_namespace_repository import RagNamespaceRepository
from rag.embedding.factory import create_embedding_service
from rag.indexing.store import SQLiteIndexStore
from rag.retrieval.service import RetrievalService as RAGRetrievalService
from schemas.retrieval.retrieval import (
    RetrievalRequest,
    RetrievalResponse,
    RetrievalRunResponse,
)
from services.retrieval_run_service import RetrievalRunService
from services.retrieval_service import RetrievalService

router = APIRouter(prefix="/conversations", tags=["Conversations"])


def get_retrieval_run_service() -> RetrievalRunService:
    # get_retrieval_service is defined below and only built when needed.
    return RetrievalRunService(retrieval_factory=lambda: get_retrieval_service())


def get_conversation_service() -> ConversationService:
    return ConversationService(retrieval_runs=get_retrieval_run_service())


@router.get("/current", response_model=ConversationDetailResponse)
def get_current_conversation(
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.get_current_conversation(owner_id)


@router.post("/current/reset-context")
def reset_current_context(
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.reset_context(owner_id)


@router.post("", response_model=ConversationResponse, status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.create_conversation(
        owner_id=owner_id,
        title=payload.title,
    )


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    items = service.list_conversations(
        owner_id=owner_id,
        limit=limit,
        offset=offset,
    )

    total = service.conversation_repository.count_by_owner(owner_id)

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_conversation(
    conversation_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.get_conversation(conversation_id, owner_id)


@router.delete(
    "/{conversation_id}",
    response_model=DeleteConversationResponse,
)
def delete_conversation(
    conversation_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.delete_conversation(conversation_id, owner_id)


@router.post(
    "/{conversation_id}/messages",
    response_model=MessageResponse,
    status_code=201,
)
def create_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.create_message(
        conversation_id=conversation_id,
        owner_id=owner_id,
        role=payload.role,
        content=payload.content,
        attachments=payload.attachments,
        metadata=payload.metadata,
    )


@router.get(
    "/{conversation_id}/messages",
    response_model=MessageListResponse,
)
def list_messages(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.list_messages(
        conversation_id=conversation_id,
        owner_id=owner_id,
        limit=limit,
        offset=offset,
    )

@router.get("/current/processing-gate")
def get_current_processing_gate(
    owner_id: str = Depends(get_current_user_id),
    service: ConversationService = Depends(get_conversation_service),
):
    return service.get_processing_gate(owner_id)

def get_retrieval_service() -> RetrievalService:
    return RetrievalService(
        document_repo=DocumentRepository(),
        namespace_repo=RagNamespaceRepository(),
        chunk_repo=ChunkRepository(),
        rag_retrieval_service=RAGRetrievalService(
            embedding_service=create_embedding_service(),
            store=SQLiteIndexStore(),
        ),
    )

@router.post(
    "/{conversation_id}/retrieve",
    response_model=RetrievalResponse,
)
def retrieve_context(
    conversation_id: str,
    payload: RetrievalRequest,
    owner_id: str = Depends(get_current_user_id),
    service: RetrievalService = Depends(get_retrieval_service),
):
    conversation = ConversationRepository().get_by_id(
        conversation_id,
        owner_id,
    )

    if conversation is None:
        raise AppException(
            404,
            "CONVERSATION_NOT_FOUND",
            "Conversation not found.",
        )

    citations = service.retrieve(
        query=payload.query,
        owner_id=owner_id,
        attachments=payload.attachments,
    )

    return {"citations": citations}


@router.get(
    "/{conversation_id}/messages/{message_id}/retrieval",
    response_model=RetrievalRunResponse,
)
def get_message_retrieval(
    conversation_id: str,
    message_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: RetrievalRunService = Depends(get_retrieval_run_service),
):
    return service.get(conversation_id, message_id, owner_id)
