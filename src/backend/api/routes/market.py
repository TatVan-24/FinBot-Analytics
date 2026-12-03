
from typing import Literal

from fastapi import APIRouter, Query

from services.market.history import HistoricalResponse
from schemas.market.gold import GoldResponse
from schemas.market.stocks import StockIndex, StockIndicesResponse, StockResponse
from schemas.market.crypto import (
    CryptoListResponse,
    CryptoResponse,
)
from schemas.market.news import NewsListResponse, HotNewsResponse
from services.market.service import market_service


router = APIRouter(prefix="/market", tags=["Market"])


Range = Literal["1D", "1W", "1M", "3M", "6M", "1Y", "ALL"]
NewsCategory = Literal["ai_technology", "stock_market", "crypto", "gold"]


@router.get("/gold", response_model=GoldResponse)
async def get_gold():
    return market_service.get_gold()


@router.get("/gold/history", response_model=HistoricalResponse)
async def get_gold_history(range_name: Range = Query(alias="range")):
    return market_service.get_gold_history(range_name)


@router.get("/stocks/indices", response_model=StockIndicesResponse)
async def get_stock_indices():
    return market_service.get_indices()


@router.get("/stocks/indices/{symbol}", response_model=StockIndex)
async def get_stock_index(symbol: str):
    return market_service.get_index(symbol)


@router.get("/stocks/indices/{symbol}/history", response_model=HistoricalResponse)
async def get_stock_index_history(
    symbol: str,
    range_name: Range = Query(alias="range"),
):
    return market_service.get_index_history(symbol, range_name)


@router.get("/stocks/{symbol}/history", response_model=HistoricalResponse)
async def get_stock_history(
    symbol: str,
    range_name: Range = Query(alias="range"),
    exchange: str = "NASDAQ",
):
    return market_service.get_stock_history(symbol, range_name, exchange)


@router.get("/stocks/{symbol}", response_model=StockResponse)
async def get_stock(symbol: str, exchange: str = "NASDAQ"):
    return market_service.get_stock(symbol, exchange)


@router.get("/crypto", response_model=CryptoListResponse)
async def get_crypto_list():
    return market_service.get_crypto_list()


@router.get("/crypto/{symbol}/history", response_model=HistoricalResponse)
async def get_crypto_history(
    symbol: str,
    range_name: Range = Query(alias="range"),
):
    return market_service.get_crypto_history(symbol, range_name)


@router.get("/crypto/{symbol}", response_model=CryptoResponse)
async def get_crypto(symbol: str):
    return market_service.get_crypto(symbol)


@router.get("/news", response_model=NewsListResponse)
async def get_news(
    category: NewsCategory | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
):
    return market_service.get_news(category, search, page, page_size)


@router.get("/news/hot", response_model=HotNewsResponse)
async def get_hot_news(
    limit: int = Query(default=5, ge=1, le=10),
):
    return market_service.get_hot_news(limit)
