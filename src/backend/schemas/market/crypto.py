
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


DataStatus = Literal["live", "delayed", "stale"]


class CryptoItem(BaseModel):
    id: str
    symbol: str
    name: str
    rank: int = Field(ge=1)
    price: float = Field(gt=0)
    change_24h: float | None = None
    change_percent_24h: float | None = None
    market_cap: float | None = Field(default=None, ge=0)
    volume_24h: float | None = Field(default=None, ge=0)
    currency: str = "USD"
    price_timestamp: datetime
    data_status: DataStatus


class CryptoListMetadata(BaseModel):
    fetched_at: datetime
    source: str


class CryptoListResponse(BaseModel):
    items: list[CryptoItem]
    metadata: CryptoListMetadata


class CryptoAsset(BaseModel):
    id: str
    symbol: str
    name: str
    asset_type: Literal["cryptocurrency"] = "cryptocurrency"


class CryptoMarket(BaseModel):
    price: float = Field(gt=0)
    currency: str = "USD"
    change_24h: float | None = None
    change_percent_24h: float | None = None
    market_cap: float | None = Field(default=None, ge=0)
    volume_24h: float | None = Field(default=None, ge=0)
    circulating_supply: float | None = Field(default=None, ge=0)
    all_time_high: float | None = Field(default=None, gt=0)


class CryptoMetadata(BaseModel):
    price_timestamp: datetime
    fetched_at: datetime
    source: str
    data_status: DataStatus


class CryptoResponse(BaseModel):
    asset: CryptoAsset
    market: CryptoMarket
    metadata: CryptoMetadata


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


class CryptoHistoryResponse(BaseModel):
    asset: CryptoAsset
    query: HistoricalQuery
    items: list[HistoricalItem]
    metadata: HistoricalMetadata
