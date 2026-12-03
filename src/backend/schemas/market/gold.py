
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GoldAsset(BaseModel):
    symbol: Literal["XAU"] = "XAU"
    name: str = "Gold"
    base_currency: str = "XAU"
    quote_currency: str = "USD"
    unit: Literal["troy_ounce"] = "troy_ounce"


class GoldMarket(BaseModel):
    price: float = Field(gt=0)
    change: float | None = None
    change_percent: float | None = None
    reference_price: float | None = Field(default=None, gt=0)
    reference_period: str = "provider_defined_daily"


class GoldMetadata(BaseModel):
    price_timestamp: datetime
    fetched_at: datetime
    source: str
    data_status: Literal["live", "delayed", "stale"]


class GoldResponse(BaseModel):
    asset: GoldAsset
    market: GoldMarket
    metadata: GoldMetadata
