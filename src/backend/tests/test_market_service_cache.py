from datetime import datetime, timedelta, timezone

import pytest

from core.exceptions import AppException
from services.market.cache import InMemoryTTLCache
from services.market.mock_provider import MockMarketProvider
from services.market.service import (
    MARKET_CACHE_TTL,
    MARKET_MAX_STALE,
    MarketService,
)


class FakeMarketProvider(MockMarketProvider):
    def __init__(self):
        self.gold_calls = 0
        self.fail_gold = False
        self.gold_price = 2700.0

    def get_gold(self):
        self.gold_calls += 1

        if self.fail_gold:
            raise RuntimeError("Provider unavailable")

        raw = super().get_gold()
        raw["price"] = self.gold_price
        return raw


@pytest.fixture
def market_setup():
    provider = FakeMarketProvider()
    cache = InMemoryTTLCache()
    service = MarketService(provider=provider, cache=cache)

    return service, provider, cache


def test_cache_miss_calls_provider_and_stores_result(market_setup):
    service, provider, cache = market_setup

    response = service.get_gold()

    assert provider.gold_calls == 1
    assert response.market.price == 2700.0

    cached = cache.get_fresh("market:gold", MARKET_CACHE_TTL)

    assert cached is not None
    assert cached["value"]["price"] == 2700.0


def test_cache_hit_does_not_call_provider_again(market_setup):
    service, provider, _ = market_setup

    first_response = service.get_gold()

    provider.gold_price = 2800.0

    second_response = service.get_gold()

    assert provider.gold_calls == 1
    assert first_response.market.price == 2700.0
    assert second_response.market.price == 2700.0


def test_expired_cache_triggers_provider_refresh(market_setup):
    service, provider, cache = market_setup

    now = datetime.now(timezone.utc)

    cache.set(
        key="market:gold",
        value={
            "value": {"price": 2600.0},
            "fetched_at": now - MARKET_CACHE_TTL - timedelta(seconds=1),
        },
        data_timestamp=now - MARKET_CACHE_TTL - timedelta(seconds=1),
        now=now - MARKET_CACHE_TTL - timedelta(seconds=1),
    )

    response = service.get_gold()

    assert provider.gold_calls == 1
    assert response.market.price == 2700.0
    assert response.metadata.data_status == "delayed"


def test_provider_failure_uses_stale_cache(market_setup):
    service, provider, cache = market_setup

    now = datetime.now(timezone.utc)
    stale_fetched_at = now - timedelta(minutes=2)

    cache.set(
        key="market:gold",
        value={
            "value": {
                "price": 2600.0,
                "change": 10.0,
                "change_percent": 0.4,
                "reference_price": 2590.0,
                "reference_period": "provider_defined_daily",
                "price_timestamp": stale_fetched_at,
            },
            "fetched_at": stale_fetched_at,
        },
        data_timestamp=stale_fetched_at,
        now=stale_fetched_at,
    )

    provider.fail_gold = True

    response = service.get_gold()

    assert provider.gold_calls == 1
    assert response.market.price == 2600.0
    assert response.metadata.data_status == "stale"
    assert response.metadata.fetched_at == stale_fetched_at


def test_provider_failure_without_valid_stale_cache_returns_503(market_setup):
    service, provider, cache = market_setup

    now = datetime.now(timezone.utc)
    expired_at = now - MARKET_MAX_STALE - timedelta(seconds=1)

    cache.set(
        key="market:gold",
        value={
            "value": {
                "price": 2600.0,
                "change": 10.0,
                "change_percent": 0.4,
                "reference_price": 2590.0,
                "reference_period": "provider_defined_daily",
                "price_timestamp": expired_at,
            },
            "fetched_at": expired_at,
        },
        data_timestamp=expired_at,
        now=expired_at,
    )

    provider.fail_gold = True

    with pytest.raises(AppException) as exc_info:
        service.get_gold()

    assert provider.gold_calls == 1
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "MARKET_DATA_UNAVAILABLE"
