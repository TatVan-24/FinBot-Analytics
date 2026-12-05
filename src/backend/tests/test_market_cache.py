
from datetime import datetime, timedelta, timezone

from services.market.cache import InMemoryTTLCache


def test_get_fresh_returns_cached_value():
    cache = InMemoryTTLCache()
    now = datetime.now(timezone.utc)

    cache.set("gold", {"price": 2650}, now=now)

    result = cache.get_fresh(
        "gold",
        ttl=timedelta(seconds=60),
        now=now + timedelta(seconds=30),
    )

    assert result == {"price": 2650}


def test_get_fresh_returns_none_after_ttl():
    cache = InMemoryTTLCache()
    now = datetime.now(timezone.utc)

    cache.set("gold", {"price": 2650}, now=now)

    result = cache.get_fresh(
        "gold",
        ttl=timedelta(seconds=60),
        now=now + timedelta(seconds=61),
    )

    assert result is None


def test_get_stale_returns_data_within_max_stale():
    cache = InMemoryTTLCache()
    now = datetime.now(timezone.utc)

    cache.set(
        "gold",
        {"price": 2650},
        data_timestamp=now,
        now=now,
    )

    result = cache.get_stale(
        "gold",
        max_stale=timedelta(minutes=5),
        now=now + timedelta(minutes=3),
    )

    assert result == {"price": 2650}


def test_get_stale_returns_none_after_max_stale():
    cache = InMemoryTTLCache()
    now = datetime.now(timezone.utc)

    cache.set(
        "gold",
        {"price": 2650},
        data_timestamp=now,
        now=now,
    )

    result = cache.get_stale(
        "gold",
        max_stale=timedelta(minutes=5),
        now=now + timedelta(minutes=6),
    )

    assert result is None


def test_cache_miss_returns_none():
    cache = InMemoryTTLCache()

    assert cache.get_fresh(
        "unknown",
        ttl=timedelta(seconds=60),
    ) is None


def test_delete_removes_cache_entry():
    cache = InMemoryTTLCache()
    cache.set("gold", {"price": 2650})

    cache.delete("gold")

    assert cache.get_stale(
        "gold",
        max_stale=timedelta(minutes=5),
    ) is None
