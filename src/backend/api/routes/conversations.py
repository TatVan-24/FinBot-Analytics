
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


router = APIRouter(prefix="/conversations", tags=["Conversations"])


def get_conversation_service() -> ConversationService:
    return ConversationService()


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