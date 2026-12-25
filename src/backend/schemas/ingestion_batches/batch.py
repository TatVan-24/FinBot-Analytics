from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BatchCreateRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1)


class BatchMemberResponse(BaseModel):
    document_id: str
    job_id: str
    job_status: str
    membership_status: str
    indexed_at: datetime | None = None
    job_error_message: str | None = None


class BatchResponse(BaseModel):
    id: str
    owner_id: str
    namespace_id: str
    generation_id: str
    status: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    error_message: str | None = None


class BatchDetailResponse(BatchResponse):
    members: list[BatchMemberResponse]