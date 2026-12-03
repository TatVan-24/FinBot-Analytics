
from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MockMarketProvider:
    """
    Deterministic demo data for local API development.
    This provider does not return real market prices.
    """

    source = "mock_provider"

    def get_gold(self) -> dict:
        now = utc_now()
        return {
            "price": 2650.50,
            "change": 12.30,
            "change_percent": 0.47,
            "reference_price": 2638.20,
            "reference_period": "provider_defined_daily",
            "price_timestamp": now,
        }

    def get_indices(self) -> list[dict]:
        now = utc_now()
        return [
            {"symbol": "SPX", "name": "S&P 500", "value": 6100.0, "change": 25.0, "change_percent": 0.41},
            {"symbol": "IXIC", "name": "NASDAQ Composite", "value": 19800.0, "change": 110.0, "change_percent": 0.56},
            {"symbol": "DJI", "name": "Dow Jones", "value": 44500.0, "change": 120.0, "change_percent": 0.27},
            {"symbol": "VIX", "name": "CBOE Volatility Index", "value": 18.5, "change": -0.4, "change_percent": -2.12},
            {"symbol": "RUT", "name": "Russell 2000", "value": 2250.0, "change": 8.0, "change_percent": 0.36},
        ]

    def get_stock(self, symbol: str, exchange: str = "NASDAQ") -> dict | None:
        stocks = {
            "AAPL": {"name": "Apple Inc.", "price": 250.50, "change": 2.30, "change_percent": 0.93, "volume": 45200000},
            "MSFT": {"name": "Microsoft Corporation", "price": 480.20, "change": 1.80, "change_percent": 0.38, "volume": 21000000},
            "NVDA": {"name": "NVIDIA Corporation", "price": 180.10, "change": 3.40, "change_percent": 1.92, "volume": 55000000},
        }
        stock = stocks.get(symbol.upper())
        if stock is None:
            return None

        now = utc_now()
        return {
            **stock,
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "previous_close": stock["price"] - stock["change"],
            "price_timestamp": now,
        }

    def get_crypto(self) -> list[dict]:
        now = utc_now()
        return [
            {
                "id": "bitcoin", "symbol": "BTC", "name": "Bitcoin", "rank": 1,
                "price": 95000.50, "change_24h": 1250.30, "change_percent_24h": 1.33,
                "market_cap": 1880000000000, "volume_24h": 35000000000,
                "price_timestamp": now,
            },
            {
                "id": "ethereum", "symbol": "ETH", "name": "Ethereum", "rank": 2,
                "price": 3500.20, "change_24h": -45.10, "change_percent_24h": -1.27,
                "market_cap": 420000000000, "volume_24h": 18000000000,
                "price_timestamp": now,
            },
            {
                "id": "tether", "symbol": "USDT", "name": "Tether", "rank": 3,
                "price": 1.0, "change_24h": 0.001, "change_percent_24h": 0.10,
                "market_cap": 140000000000, "volume_24h": 60000000000,
                "price_timestamp": now,
            },
        ]

    def get_crypto_detail(self, symbol: str) -> dict | None:
        return next(
            (item for item in self.get_crypto() if item["symbol"] == symbol.upper()),
            None,
        )

    def get_history(
        self,
        asset: dict,
        range_name: str,
    ) -> list[dict]:
        now = utc_now()
        interval_config = {
            "1D": (timedelta(hours=1), "5m"),
            "1W": (timedelta(hours=6), "1h"),
            "1M": (timedelta(days=1), "1d"),
            "3M": (timedelta(days=3), "1d"),
            "6M": (timedelta(days=7), "1d"),
            "1Y": (timedelta(days=14), "1d"),
            "ALL": (timedelta(days=30), "provider_supported"),
        }
        step, _ = interval_config[range_name]
        count = 24 if range_name == "1D" else 12

        return [
            {
                "timestamp": now - step * (count - index - 1),
                "price": round(100 + index * 1.25, 2),
                "volume": 1000000 + index * 25000,
            }
            for index in range(count)
        ]

    def get_news(self) -> list[dict]:
        now = utc_now()
        articles = [
            ("news_001", "Technology companies expand AI investments", "ai_technology"),
            ("news_002", "Global stocks show mixed market performance", "stock_market"),
            ("news_003", "Cryptocurrency market sees renewed activity", "crypto"),
            ("news_004", "Gold attracts investors amid market uncertainty", "gold"),
            ("news_005", "New AI tools reshape financial research", "ai_technology"),
            ("news_006", "Digital assets remain in focus for investors", "crypto"),
        ]

        return [
            {
                "id": article_id,
                "title": title,
                "summary": f"Demo summary for: {title}",
                "category": category,
                "source": {
                    "name": "Demo Financial News",
                    "url": "https://example.com",
                },
                "published_at": now - timedelta(hours=index),
                "image_url": None,
                "article_url": f"https://example.com/{article_id}",
                "is_hot": index < 3,
            }
            for index, (article_id, title, category) in enumerate(articles)
        ]
