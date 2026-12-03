
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


NewsCategory = Literal[
    "ai_technology",
    "stock_market",
    "crypto",
    "gold",
]


class NewsSource(BaseModel):
    name: str
    url: HttpUrl


class NewsItem(BaseModel):
    id: str
    title: str
    summary: str
    category: NewsCategory
    source: NewsSource
    published_at: datetime
    image_url: HttpUrl | None = None
    article_url: HttpUrl
    is_hot: bool = False


class NewsPagination(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class NewsListResponse(BaseModel):
    items: list[NewsItem]
    pagination: NewsPagination


class HotNewsResponse(BaseModel):
    items: list[NewsItem]
