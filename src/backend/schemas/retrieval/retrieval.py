from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RetrievalRequest(BaseModel):
    query: str = Field(min_length=1)
    attachments: list[str] | None = None

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must not be empty.")
        return value


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    document_id: str
    chunk_index: int
    score: float
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievalResponse(BaseModel):
    citations: list[Citation]


class RetrievalRunResponse(BaseModel):
    message_id: str
    status: str
    generation_id: str | None = None
    error_code: str | None = None
    citations: list[Citation]
