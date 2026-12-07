
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


# config.py -> embedding -> rag -> src -> project root
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class EmbeddingSettings(BaseSettings):
    provider: str = "nvidia"
    model_name: Optional[str] = None

    api_key: Optional[SecretStr] = None
    base_url: str = "https://integrate.api.nvidia.com/v1"

    dimension: Optional[int] = Field(default=None, gt=0)
    batch_size: int = Field(default=32, gt=0)

    timeout_seconds: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0)

    usage_logging_enabled: bool = True

    model_config = SettingsConfigDict(
        env_prefix="EMBEDDING_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        protected_namespaces=("settings_",),
    )


@lru_cache
def get_embedding_settings() -> EmbeddingSettings:
    return EmbeddingSettings()
