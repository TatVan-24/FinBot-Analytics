from pydantic import BaseModel, Field


class DeletionConfirmationRequest(BaseModel):
    lock_token: str = Field(min_length=1)


class DeletionConfirmationResponse(BaseModel):
    document_id: str
    lock_token: str
    expires_at: str
