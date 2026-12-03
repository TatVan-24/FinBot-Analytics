from typing import Any, Protocol
from typing import Any, Protocol, runtime_checkable

@runtime_checkable
class MarketProvider(Protocol):
    """
    Contract that every market data provider must implement.
    """

    source: str

    def get_gold(self) -> dict[str, Any]:
        ...

    def get_indices(self) -> list[dict[str, Any]]:
        ...

    def get_stock(
        self,
        symbol: str,
        exchange: str = "NASDAQ",
    ) -> dict[str, Any] | None:
        ...

    def get_crypto(self) -> list[dict[str, Any]]:
        ...

    def get_crypto_detail(
        self,
        symbol: str,
    ) -> dict[str, Any] | None:
        ...

    def get_history(
        self,
        asset: dict[str, Any],
        range_name: str,
    ) -> list[dict[str, Any]]:
        ...

    def get_news(self) -> list[dict[str, Any]]:
        ...