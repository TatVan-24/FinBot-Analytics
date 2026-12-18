
import pytest

import rag.embedding.factory as factory_module
from rag.embedding.config import EmbeddingSettings
from rag.embedding.nvidia_provider import NvidiaEmbeddingProvider


def test_factory_creates_nvidia_provider(monkeypatch):
    settings = EmbeddingSettings(
        _env_file=None,
        provider="nvidia",
        model_name="test-model",
    )

    monkeypatch.setattr(
        factory_module,
        "get_embedding_settings",
        lambda: settings,
    )

    provider = factory_module.create_embedding_provider()

    assert isinstance(provider, NvidiaEmbeddingProvider)


def test_factory_rejects_unsupported_provider(monkeypatch):
    settings = EmbeddingSettings(
        _env_file=None,
        provider="unknown",
    )

    monkeypatch.setattr(
        factory_module,
        "get_embedding_settings",
        lambda: settings,
    )

    with pytest.raises(ValueError, match="Unsupported embedding provider"):
        factory_module.create_embedding_provider()

def test_factory_injects_same_settings_into_provider(monkeypatch):
    settings = EmbeddingSettings(
        _env_file=None,
        provider="nvidia",
        model_name="test-model",
        dimension=3,
        batch_size=8,
    )

    monkeypatch.setattr(
        factory_module,
        "get_embedding_settings",
        lambda: settings,
    )

    provider = factory_module.create_embedding_provider()

    assert provider.settings is settings


def test_factory_creates_configured_embedding_service(monkeypatch):
    settings = EmbeddingSettings(
        _env_file=None,
        provider="nvidia",
        model_name="test-model",
        dimension=3,
        batch_size=8,
        usage_logging_enabled=False,
    )

    monkeypatch.setattr(
        factory_module,
        "get_embedding_settings",
        lambda: settings,
    )

    service = factory_module.create_embedding_service()

    assert service.expected_dimension == 3
    assert service.batch_size == 8
    assert service.usage_tracker is None