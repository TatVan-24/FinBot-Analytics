
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


DataStatus = Literal["live", "delayed", "stale"]


class IndexMetadata(BaseModel):
    price_timestamp: datetime
    source: str
    data_status: DataStatus


class StockMetadata(BaseModel):
    price_timestamp: datetime
    fetched_at: datetime
    source: str
    data_status: DataStatus


class StockIndex(BaseModel):
    symbol: str
    name: str
    value: float = Field(gt=0)
    unit: Literal["index_points"] = "index_points"
    change: float | None = None
    change_percent: float | None = None
    metadata: IndexMetadata


class StockIndicesResponse(BaseModel):
    items: list[StockIndex]
    metadata: dict


class StockAsset(BaseModel):
    symbol: str
    name: str
    asset_type: Literal["stock"] = "stock"
    exchange: str
    market: str
    currency: str = "USD"


class StockMarket(BaseModel):
    price: float = Field(gt=0)
    change: float | None = None
    change_percent: float | None = None
    previous_close: float | None = Field(default=None, gt=0)
    volume: int | None = Field(default=None, ge=0)


class StockResponse(BaseModel):
    asset: StockAsset
    market: StockMarket
    metadata: StockMetadata
