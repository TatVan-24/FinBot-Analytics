from services.market.mock_provider import MockMarketProvider
from services.market.provider import MarketProvider
import logging

from datetime import datetime, timedelta, timezone
from typing import Callable, Any

from services.market.cache import InMemoryTTLCache

from core.exceptions import AppException
from schemas.market.gold import (
    GoldAsset,
    GoldMarket,
    GoldMetadata,
    GoldResponse,
)
from schemas.market.stocks import (
    IndexMetadata,
    StockIndex,
    StockIndicesResponse,
    StockAsset,
    StockMarket,
    StockMetadata,
    StockResponse,
)
from schemas.market.crypto import (
    CryptoItem,
    CryptoListMetadata,
    CryptoListResponse,
    CryptoAsset,
    CryptoMarket,
    CryptoMetadata,
    CryptoResponse,
)
from services.market.history import (
    HistoricalItem,
    HistoricalMetadata,
    HistoricalQuery,
    HistoricalResponse,
)
from schemas.market.news import (
    NewsItem,
    NewsListResponse,
    NewsPagination,
    HotNewsResponse,
)

logger = logging.getLogger(__name__)

MARKET_CACHE_TTL = timedelta(seconds=60)
MARKET_MAX_STALE = timedelta(minutes=5)

HISTORY_CACHE_TTL = timedelta(minutes=5)
HISTORY_MAX_STALE = timedelta(minutes=30)

class MarketService:
    def __init__(
        self,
        provider: MarketProvider | None = None,
        cache: InMemoryTTLCache | None = None,
    ):
        self.provider = (
            provider if provider is not None else MockMarketProvider()
        )
        self.cache = (
            cache if cache is not None else InMemoryTTLCache()
        )

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    def _get_cached_data(
        self,
        key: str,
        fetcher: Callable[[], Any],
        ttl: timedelta,
        max_stale: timedelta,
        timestamp_getter: Callable[[Any], datetime | None] | None = None,
    ) -> tuple[Any, datetime, str]:
        cached = self.cache.get_fresh(key, ttl)

        if cached is not None:
            logger.debug("Market cache hit: %s", key)
            return (
                cached["value"],
                cached["fetched_at"],
                "delayed",
            )

        logger.debug("Market cache miss: %s", key)

        try:
            value = fetcher()

            if value is None:
                return value, self._now(), "delayed"

            fetched_at = self._now()
            data_timestamp = (
                timestamp_getter(value)
                if timestamp_getter
                else None
            )

            self.cache.set(
                key=key,
                value={
                    "value": value,
                    "fetched_at": fetched_at,
                },
                data_timestamp=data_timestamp,
                now=fetched_at,
            )

            return value, fetched_at, "delayed"

        except Exception as exc:
            logger.warning(
                "Market provider failed for %s: %s",
                key,
                exc,
            )

            stale = self.cache.get_stale(key, max_stale)

            if stale is not None:
                logger.warning("Using stale market cache: %s", key)
                return (
                    stale["value"],
                    stale["fetched_at"],
                    "stale",
                )

            logger.exception(
                "No usable market cache available: %s",
                key,
            )

            raise AppException(
                503,
                "MARKET_DATA_UNAVAILABLE",
                "Market data provider is currently unavailable",
            ) from exc
    

    @staticmethod
    def _not_found(message: str):
        raise AppException(404, "ASSET_NOT_FOUND", message)

    def get_gold(self) -> GoldResponse:
        raw, fetched_at, data_status = self._get_cached_data(
            key="market:gold",
            fetcher=self.provider.get_gold,
            ttl=MARKET_CACHE_TTL,
            max_stale=MARKET_MAX_STALE,
            timestamp_getter=lambda value: value.get("price_timestamp"),
        )

        return GoldResponse(
            asset=GoldAsset(),
            market=GoldMarket(
                price=raw["price"],
                change=raw["change"],
                change_percent=raw["change_percent"],
                reference_price=raw["reference_price"],
                reference_period=raw["reference_period"],
            ),
            metadata=GoldMetadata(
                price_timestamp=raw["price_timestamp"],
                fetched_at=fetched_at,
                source=self.provider.source,
                data_status=data_status,
            ),
        )

    def get_indices(self) -> StockIndicesResponse:
        raw_items, fetched_at, data_status = self._get_cached_data(
            key="market:indices",
            fetcher=self.provider.get_indices,
            ttl=MARKET_CACHE_TTL,
            max_stale=MARKET_MAX_STALE,
        )

        items = [
            StockIndex(
                **raw,
                metadata=IndexMetadata(
                    price_timestamp=fetched_at,
                    source=self.provider.source,
                    data_status=data_status,
                ),
            )
            for raw in raw_items
        ]

        return StockIndicesResponse(
            items=items,
            metadata={
                "fetched_at": fetched_at,
                "source": self.provider.source,
            },
        )

    def get_index(self, symbol: str) -> StockIndex:
        index = next(
            (
                item for item in self.get_indices().items
                if item.symbol == symbol.upper()
            ),
            None,
        )
        if index is None:
            self._not_found(f"Stock index '{symbol}' was not found")
        return index

    def get_stock(
        self,
        symbol: str,
        exchange: str = "NASDAQ",
    ) -> StockResponse:
        normalized_symbol = symbol.upper()
        normalized_exchange = exchange.upper()

        raw, fetched_at, data_status = self._get_cached_data(
            key=f"market:stock:{normalized_exchange}:{normalized_symbol}",
            fetcher=lambda: self.provider.get_stock(
                normalized_symbol,
                normalized_exchange,
            ),
            ttl=MARKET_CACHE_TTL,
            max_stale=MARKET_MAX_STALE,
            timestamp_getter=lambda value: value.get("price_timestamp"),
        )

        if raw is None:
            self._not_found(f"Stock '{normalized_symbol}' was not found")

        return StockResponse(
            asset=StockAsset(
                symbol=raw["symbol"],
                name=raw["name"],
                exchange=raw["exchange"],
                market="US",
                currency="USD",
            ),
            market=StockMarket(
                price=raw["price"],
                change=raw["change"],
                change_percent=raw["change_percent"],
                previous_close=raw["previous_close"],
                volume=raw["volume"],
            ),
            metadata=StockMetadata(
                price_timestamp=raw["price_timestamp"],
                fetched_at=fetched_at,
                source=self.provider.source,
                data_status=data_status,
            ),
        )

    def get_crypto_list(self) -> CryptoListResponse:
        raw_items, fetched_at, data_status = self._get_cached_data(
            key="market:crypto:list",
            fetcher=self.provider.get_crypto,
            ttl=MARKET_CACHE_TTL,
            max_stale=MARKET_MAX_STALE,
        )

        items = [
            CryptoItem(
                **raw,
                currency="USD",
                data_status=data_status,
            )
            for raw in raw_items[:10]
        ]

        return CryptoListResponse(
            items=items,
            metadata=CryptoListMetadata(
                fetched_at=fetched_at,
                source=self.provider.source,
            ),
        )

    def get_crypto(self, symbol: str) -> CryptoResponse:
        normalized_symbol = symbol.upper()

        raw, fetched_at, data_status = self._get_cached_data(
            key=f"market:crypto:{normalized_symbol}",
            fetcher=lambda: self.provider.get_crypto_detail(
                normalized_symbol
            ),
            ttl=MARKET_CACHE_TTL,
            max_stale=MARKET_MAX_STALE,
            timestamp_getter=lambda value: value.get("price_timestamp"),
        )

        if raw is None:
            self._not_found(
                f"Cryptocurrency '{normalized_symbol}' was not found"
            )

        return CryptoResponse(
            asset=CryptoAsset(
                id=raw["id"],
                symbol=raw["symbol"],
                name=raw["name"],
            ),
            market=CryptoMarket(
                price=raw["price"],
                currency="USD",
                change_24h=raw["change_24h"],
                change_percent_24h=raw["change_percent_24h"],
                market_cap=raw["market_cap"],
                volume_24h=raw["volume_24h"],
            ),
            metadata=CryptoMetadata(
                price_timestamp=raw["price_timestamp"],
                fetched_at=fetched_at,
                source=self.provider.source,
                data_status=data_status,
            ),
        )

    def get_history(
        self,
        asset: dict,
        range_name: str,
    ) -> HistoricalResponse:
        intervals = {
            "1D": "5m",
            "1W": "1h",
            "1M": "1d",
            "3M": "1d",
            "6M": "1d",
            "1Y": "1d",
            "ALL": "provider_supported",
        }

        symbol = asset.get("symbol", "unknown")
        exchange = asset.get("exchange", "")

        cache_key = f"history:{symbol}:{exchange}:{range_name}"

        raw_items, fetched_at, _ = self._get_cached_data(
            key=cache_key,
            fetcher=lambda: self.provider.get_history(
                asset,
                range_name,
            ),
            ttl=HISTORY_CACHE_TTL,
            max_stale=HISTORY_MAX_STALE,
        )

        return HistoricalResponse(
            asset=asset,
            query=HistoricalQuery(
                range=range_name,
                interval=intervals[range_name],
            ),
            items=[
                HistoricalItem(**item)
                for item in raw_items
            ],
            metadata=HistoricalMetadata(
                fetched_at=fetched_at,
                source=self.provider.source,
            ),
        )

    def get_gold_history(self, range_name: str) -> HistoricalResponse:
        return self.get_history(
            {"symbol": "XAU", "name": "Gold", "currency": "USD"},
            range_name,
        )

    def get_stock_history(
        self,
        symbol: str,
        range_name: str,
        exchange: str = "NASDAQ",
    ) -> HistoricalResponse:
        stock = self.get_stock(symbol, exchange)
        return self.get_history(
            stock.asset.model_dump(),
            range_name,
        )

    def get_index_history(
        self,
        symbol: str,
        range_name: str,
    ) -> HistoricalResponse:
        index = self.get_index(symbol)
        return self.get_history(
            index.model_dump(exclude={"metadata"}),
            range_name,
        )

    def get_crypto_history(
        self,
        symbol: str,
        range_name: str,
    ) -> HistoricalResponse:
        crypto = self.get_crypto(symbol)
        return self.get_history(
            crypto.asset.model_dump(),
            range_name,
        )

    def get_news(
        self,
        category: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 10,
    ) -> NewsListResponse:
        articles = self.provider.get_news()

        if category:
            articles = [
                item for item in articles
                if item["category"] == category
            ]

        if search:
            keyword = search.casefold()
            articles = [
                item for item in articles
                if keyword in item["title"].casefold()
                or keyword in item["summary"].casefold()
            ]

        total = len(articles)
        start = (page - 1) * page_size
        selected = articles[start:start + page_size]

        return NewsListResponse(
            items=[NewsItem(**item) for item in selected],
            pagination=NewsPagination(
                page=page,
                page_size=page_size,
                total_items=total,
                total_pages=(total + page_size - 1) // page_size,
            ),
        )

    def get_hot_news(self, limit: int = 5) -> HotNewsResponse:
        articles = [
            NewsItem(**item)
            for item in self.provider.get_news()
            if item["is_hot"]
        ]
        return HotNewsResponse(items=articles[:limit])


market_service = MarketService()
