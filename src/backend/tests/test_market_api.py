
import pytest
from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


# -------------------------
# Gold
# -------------------------

def test_get_gold_success():
    response = client.get("/api/v1/market/gold")

    assert response.status_code == 200

    data = response.json()

    assert data["asset"]["symbol"] == "XAU"
    assert data["asset"]["unit"] == "troy_ounce"
    assert data["market"]["price"] > 0
    assert data["metadata"]["source"] == "mock_provider"
    assert data["metadata"]["data_status"] == "delayed"


def test_get_gold_history_success():
    response = client.get(
        "/api/v1/market/gold/history",
        params={"range": "1M"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["query"]["range"] == "1M"
    assert data["query"]["interval"] == "1d"
    assert len(data["items"]) > 0


# -------------------------
# Stocks
# -------------------------

def test_get_stock_indices_returns_five_items():
    response = client.get("/api/v1/market/stocks/indices")

    assert response.status_code == 200

    data = response.json()

    assert len(data["items"]) == 5

    symbols = {item["symbol"] for item in data["items"]}

    assert symbols == {"SPX", "IXIC", "DJI", "VIX", "RUT"}


@pytest.mark.parametrize(
    "symbol",
    ["SPX", "IXIC", "DJI", "VIX", "RUT"],
)
def test_get_stock_index_success(symbol):
    response = client.get(
        f"/api/v1/market/stocks/indices/{symbol}"
    )

    assert response.status_code == 200
    assert response.json()["symbol"] == symbol


def test_get_stock_success():
    response = client.get("/api/v1/market/stocks/AAPL")

    assert response.status_code == 200

    data = response.json()

    assert data["asset"]["symbol"] == "AAPL"
    assert data["asset"]["asset_type"] == "stock"
    assert data["market"]["price"] > 0


def test_get_unknown_stock_returns_404():
    response = client.get("/api/v1/market/stocks/UNKNOWN")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ASSET_NOT_FOUND"


def test_get_stock_history_success():
    response = client.get(
        "/api/v1/market/stocks/AAPL/history",
        params={"range": "1M"},
    )

    assert response.status_code == 200
    assert response.json()["query"]["range"] == "1M"


# -------------------------
# Crypto
# -------------------------

def test_get_crypto_list_success():
    response = client.get("/api/v1/market/crypto")

    assert response.status_code == 200

    data = response.json()

    assert len(data["items"]) <= 10
    assert len(data["items"]) > 0
    assert data["items"][0]["symbol"] == "BTC"


def test_get_crypto_detail_success():
    response = client.get("/api/v1/market/crypto/BTC")

    assert response.status_code == 200

    data = response.json()

    assert data["asset"]["id"] == "bitcoin"
    assert data["asset"]["symbol"] == "BTC"
    assert data["market"]["price"] > 0


def test_get_unknown_crypto_returns_404():
    response = client.get("/api/v1/market/crypto/UNKNOWN")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ASSET_NOT_FOUND"


def test_get_crypto_history_success():
    response = client.get(
        "/api/v1/market/crypto/BTC/history",
        params={"range": "1M"},
    )

    assert response.status_code == 200
    assert response.json()["query"]["range"] == "1M"


# -------------------------
# News
# -------------------------

def test_get_news_success():
    response = client.get("/api/v1/market/news")

    assert response.status_code == 200

    data = response.json()

    assert len(data["items"]) > 0
    assert data["pagination"]["page"] == 1
    assert data["pagination"]["page_size"] == 10


def test_filter_news_by_category():
    response = client.get(
        "/api/v1/market/news",
        params={"category": "crypto"},
    )

    assert response.status_code == 200

    for item in response.json()["items"]:
        assert item["category"] == "crypto"


def test_search_news():
    response = client.get(
        "/api/v1/market/news",
        params={"search": "AI"},
    )

    assert response.status_code == 200

    for item in response.json()["items"]:
        text = f"{item['title']} {item['summary']}".casefold()
        assert "ai" in text


def test_news_pagination():
    response = client.get(
        "/api/v1/market/news",
        params={"page": 1, "page_size": 2},
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data["items"]) <= 2
    assert data["pagination"]["page_size"] == 2


def test_get_hot_news_success():
    response = client.get(
        "/api/v1/market/news/hot",
        params={"limit": 2},
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data["items"]) <= 2
    assert all(item["is_hot"] for item in data["items"])


# -------------------------
# Request validation
# -------------------------

def test_invalid_history_range_returns_422():
    response = client.get(
        "/api/v1/market/gold/history",
        params={"range": "INVALID"},
    )

    assert response.status_code == 422


def test_invalid_news_page_returns_422():
    response = client.get(
        "/api/v1/market/news",
        params={"page": 0},
    )

    assert response.status_code == 422


def test_invalid_news_page_size_returns_422():
    response = client.get(
        "/api/v1/market/news",
        params={"page_size": 100},
    )

    assert response.status_code == 422


def test_validation_error_uses_standard_error_schema():
    response = client.get(
        "/api/v1/market/news",
        params={"page": 0},
    )

    assert response.status_code == 422

    data = response.json()

    assert "error" in data
    assert data["error"]["code"] == "VALIDATION_ERROR"
    assert data["error"]["message"] == "Request validation failed"
    assert len(data["error"]["details"]["fields"]) > 0


def test_unknown_stock_error_uses_standard_error_schema():
    response = client.get("/api/v1/market/stocks/UNKNOWN")

    assert response.status_code == 404

    data = response.json()

    assert data["error"]["code"] == "ASSET_NOT_FOUND"
    assert data["error"]["message"]
