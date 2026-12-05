
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReportCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str
    status: str = "draft"
    summary: str = ""
    html: str = ""
    type: Literal["NOTE", "REPORT"] = "REPORT"


class ReportResponse(BaseModel):
    id: str
    title: str
    category: str
    status: str
    summary: str
    html: str
    type: Literal["NOTE", "REPORT"]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportListResponse(BaseModel):
    items: list[ReportResponse]
    total: int
