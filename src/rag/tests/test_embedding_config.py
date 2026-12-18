
from pathlib import Path

import pytest
from pydantic import ValidationError

from rag.embedding.config import (
    PROJECT_ROOT,
    EmbeddingSettings,
)


def test_project_root_points_to_repository_root():
    assert (PROJECT_ROOT / ".git").exists()


def test_default_embedding_settings():
    settings = EmbeddingSettings(_env_file=None)

    assert settings.provider == "nvidia"
    assert settings.model_name is None
    assert settings.api_key is None
    assert settings.dimension is None
    assert settings.batch_size == 32
    assert settings.timeout_seconds == 30.0
    assert settings.max_retries == 2
    assert settings.usage_logging_enabled is True


def test_settings_read_embedding_environment_variables(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "nvidia")
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "test-model")
    monkeypatch.setenv("EMBEDDING_DIMENSION", "1024")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "16")

    settings = EmbeddingSettings(_env_file=None)

    assert settings.model_name == "test-model"
    assert settings.dimension == 1024
    assert settings.batch_size == 16


@pytest.mark.parametrize(
    "overrides",
    [
        {"batch_size": 0},
        {"dimension": 0},
        {"timeout_seconds": 0},
        {"max_retries": -1},
    ],
)
def test_invalid_embedding_settings_are_rejected(overrides):
    with pytest.raises(ValidationError):
        EmbeddingSettings(_env_file=None, **overrides)


def test_empty_optional_values_are_normalized():
    settings = EmbeddingSettings(
        _env_file=None,
        model_name="",
        api_key="",
        dimension="",
    )

    assert settings.model_name is None
    assert settings.api_key is None
    assert settings.dimension is None
