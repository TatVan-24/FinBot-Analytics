
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.database_paths import PROJECT_ROOT, get_runtime_paths


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "Financial Analysis API"
    app_version: str = "0.1.0"
    db_env: Literal["local", "prod", "test"] = "local"
    environment: str = Field(
        default_factory=lambda data: "prod" if data.get("db_env") == "prod" else "local"
    )

    observability_enabled: bool = True
    observability_log_level: str = "INFO"
    observability_console_enabled: bool = True
    observability_file_enabled: bool = True
    observability_log_dir: Path = Path("monitoring/logs")
    observability_hash_key: str = ""

    cors_origins: list[str] = ["http://localhost:5173"]

    archive_directory: Path = Field(
        default_factory=lambda data: get_runtime_paths(data["db_env"]).archive_directory
    )
    upload_directory: Path = Field(
        default_factory=lambda data: get_runtime_paths(data["db_env"]).upload_directory
    )
    max_upload_size_bytes: int = 10 * 1024 * 1024

    ingestion_lease_seconds: int = Field(default=120, gt=0)
    ingestion_heartbeat_ratio: float = Field(default=0.25, gt=0, le=1)
    ingestion_max_attempts: int = Field(default=3, gt=0)

    ingestion_worker_id: str | None = Field(default=None, min_length=1)
    ingestion_worker_poll_interval_seconds: float = Field(
        default=5.0,
        gt=0,
    )
    ingestion_worker_drain_timeout_seconds: float = Field(
        default=300.0,
        gt=0,
    )
    ingestion_worker_heartbeat_join_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
    )
    retrieval_top_k: int = Field(
        default=15,
        gt=0,
        validation_alias="RAG_RETRIEVAL_TOP_K",
    )
    @property
    def ingestion_heartbeat_interval_seconds(self) -> int:
        return int(
            self.ingestion_lease_seconds
            * self.ingestion_heartbeat_ratio
        )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

