
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateRequest(BaseModel):
    title: str = "New conversation"


class ConversationResponse(BaseModel):
    id: str
    owner_id: str
    title: str
    created_at: str
    updated_at: str

    model_config = ConfigDict(from_attributes=True)


class MessageCreateRequest(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str
    attachments: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    attachments: list[str]
    created_at: str
    metadata: dict


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse]


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int
    limit: int
    offset: int


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    total: int
    limit: int
    offset: int


class DeleteConversationResponse(BaseModel):
    id: str
    deleted: bool
