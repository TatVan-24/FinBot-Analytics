
import json

import httpx
import pytest
from pydantic import SecretStr

import rag.embedding.nvidia_provider as nvidia_module
from rag.embedding.config import EmbeddingSettings
from rag.embedding.nvidia_provider import (
    EmbeddingProviderError,
    NvidiaEmbeddingProvider,
)


def make_settings(**overrides):
    defaults = {
        "provider": "nvidia",
        "model_name": "test-model",
        "api_key": SecretStr("test-api-key"),
        "base_url": "https://test.nvidia.example/v1",
        "dimension": 3,
        "batch_size": 32,
        "timeout_seconds": 5,
        "max_retries": 0,
        "usage_logging_enabled": True,
    }
    defaults.update(overrides)
    return EmbeddingSettings(_env_file=None, **defaults)


def make_provider(monkeypatch, handler, **settings_overrides):
    settings = make_settings(**settings_overrides)
    monkeypatch.setattr(
        nvidia_module,
        "get_embedding_settings",
        lambda: settings,
    )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
    )
    return NvidiaEmbeddingProvider(client=client), client


def success_payload():
    return {
        "model": "test-model",
        "data": [
            {"index": 1, "embedding": [0.4, 0.5, 0.6]},
            {"index": 0, "embedding": [0.1, 0.2, 0.3]},
        ],
        "usage": {
            "prompt_tokens": 10,
            "total_tokens": 10,
        },
    }


def test_document_request_uses_passage_input_type(monkeypatch):
    def handler(request):
        body = json.loads(request.content)

        assert request.method == "POST"
        assert request.url.path == "/v1/embeddings"
        assert request.headers["Authorization"] == "Bearer test-api-key"
        assert body["model"] == "test-model"
        assert body["input"] == ["hello"]
        assert body["input_type"] == "passage"

        return httpx.Response(200, json=success_payload())

    provider, client = make_provider(monkeypatch, handler)

    try:
        result = provider.embed(["hello"], "document")

        assert result.provider == "nvidia"
        assert result.model == "test-model"
        assert result.dimension == 3
    finally:
        client.close()


def test_query_request_uses_query_input_type(monkeypatch):
    def handler(request):
        body = json.loads(request.content)
        assert body["input_type"] == "query"

        return httpx.Response(200, json=success_payload())

    provider, client = make_provider(monkeypatch, handler)

    try:
        provider.embed(["hello"], "query")
    finally:
        client.close()


def test_response_embeddings_are_sorted_by_index(monkeypatch):
    def handler(request):
        return httpx.Response(200, json=success_payload())

    provider, client = make_provider(monkeypatch, handler)

    try:
        result = provider.embed(["first", "second"], "document")

        assert result.embeddings == [
            [0.1, 0.2, 0.3],
            [0.4, 0.5, 0.6],
        ]
    finally:
        client.close()


def test_response_usage_is_parsed(monkeypatch):
    def handler(request):
        return httpx.Response(200, json=success_payload())

    provider, client = make_provider(monkeypatch, handler)

    try:
        result = provider.embed(["hello", "world"], "document")

        assert result.usage.input_tokens == 10
        assert result.usage.total_tokens == 10
        assert result.usage.is_estimated is False
    finally:
        client.close()


def test_missing_api_key_is_rejected(monkeypatch):
    provider, client = make_provider(
        monkeypatch,
        lambda request: httpx.Response(200),
        api_key=None,
    )

    try:
        with pytest.raises(EmbeddingProviderError, match="API key"):
            provider.embed(["hello"], "document")
    finally:
        client.close()


def test_missing_model_is_rejected(monkeypatch):
    provider, client = make_provider(
        monkeypatch,
        lambda request: httpx.Response(200),
        model_name=None,
    )

    try:
        with pytest.raises(EmbeddingProviderError, match="model name"):
            provider.embed(["hello"], "document")
    finally:
        client.close()


def test_http_authentication_error_is_wrapped(monkeypatch):
    def handler(request):
        return httpx.Response(401, json={"detail": "Unauthorized"})

    provider, client = make_provider(monkeypatch, handler)

    try:
        with pytest.raises(EmbeddingProviderError, match="HTTP 401"):
            provider.embed(["hello"], "document")
    finally:
        client.close()


def test_retry_on_rate_limit(monkeypatch):
    calls = 0
    monkeypatch.setattr(nvidia_module.time, "sleep", lambda _: None)

    def handler(request):
        nonlocal calls
        calls += 1

        if calls == 1:
            return httpx.Response(429)

        return httpx.Response(200, json=success_payload())

    provider, client = make_provider(
        monkeypatch,
        handler,
        max_retries=1,
    )

    try:
        result = provider.embed(["hello", "world"], "document")

        assert calls == 2
        assert len(result.embeddings) == 2
    finally:
        client.close()


def test_invalid_response_structure_is_rejected(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "data": [{"embedding": [0.1, 0.2, 0.3]}],
            },
        )

    provider, client = make_provider(monkeypatch, handler)

    try:
        with pytest.raises(EmbeddingProviderError, match="invalid embedding response"):
            provider.embed(["hello"], "document")
    finally:
        client.close()


def test_duplicate_embedding_indices_are_rejected(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "data": [
                    {"index": 0, "embedding": [0.1, 0.2, 0.3]},
                    {"index": 0, "embedding": [0.4, 0.5, 0.6]},
                ],
            },
        )

    provider, client = make_provider(monkeypatch, handler)

    try:
        with pytest.raises(EmbeddingProviderError, match="invalid embedding response"):
            provider.embed(["first", "second"], "document")
    finally:
        client.close()


def test_network_error_is_wrapped(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("connection failed")

    provider, client = make_provider(monkeypatch, handler)

    try:
        with pytest.raises(EmbeddingProviderError, match="Unable to connect"):
            provider.embed(["hello"], "document")
    finally:
        client.close()
