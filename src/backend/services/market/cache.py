
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import RLock
from typing import Any


@dataclass(frozen=True)
class CacheEntry:
    value: Any
    cached_at: datetime
    data_timestamp: datetime | None = None


class InMemoryTTLCache:
    def __init__(self):
        self._entries: dict[str, CacheEntry] = {}
        self._lock = RLock()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def set(
        self,
        key: str,
        value: Any,
        data_timestamp: datetime | None = None,
        now: datetime | None = None,
    ) -> None:
        entry = CacheEntry(
            value=deepcopy(value),
            cached_at=now or self._now(),
            data_timestamp=data_timestamp,
        )

        with self._lock:
            self._entries[key] = entry

    def get_fresh(
        self,
        key: str,
        ttl: timedelta,
        now: datetime | None = None,
    ) -> Any | None:
        with self._lock:
            entry = self._entries.get(key)

        if entry is None:
            return None

        current_time = now or self._now()
        age = current_time - entry.cached_at

        if age < timedelta(0) or age > ttl:
            return None

        return deepcopy(entry.value)

    def get_stale(
        self,
        key: str,
        max_stale: timedelta,
        now: datetime | None = None,
    ) -> Any | None:
        with self._lock:
            entry = self._entries.get(key)

        if entry is None:
            return None

        current_time = now or self._now()
        freshness_timestamp = entry.data_timestamp or entry.cached_at
        age = current_time - freshness_timestamp

        if age < timedelta(0) or age > max_stale:
            return None

        return deepcopy(entry.value)

    def delete(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
