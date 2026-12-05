from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ConversationCreateRequest(BaseModel):
    title: str = "New conversation"


class ConversationResponse(BaseModel):
    id: str
    owner_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class MessageCreateRequest(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(min_length=1)
    attachments: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    segment_id: str | None = None
    role: str
    content: str
    attachments: list[str]
    created_at: datetime
    metadata: dict[str, Any]


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse]
    active_context: dict[str, Any] | None = None


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    total: int
    limit: int
    offset: int

class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int
    limit: int
    offset: int


class DeleteConversationResponse(BaseModel):
    id: str
    deleted: bool