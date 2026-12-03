
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HistoricalQuery(BaseModel):
    range: Literal["1D", "1W", "1M", "3M", "6M", "1Y", "ALL"]
    interval: str


class HistoricalItem(BaseModel):
    timestamp: datetime
    price: float = Field(ge=0)
    volume: float | None = Field(default=None, ge=0)


class HistoricalMetadata(BaseModel):
    fetched_at: datetime
    source: str


class HistoricalResponse(BaseModel):
    asset: dict
    query: HistoricalQuery
    items: list[HistoricalItem]
    metadata: HistoricalMetadata
