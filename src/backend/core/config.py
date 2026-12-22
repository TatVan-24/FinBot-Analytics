
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "Financial Analysis API"
    app_version: str = "0.1.0"
    environment: str = "local"

    cors_origins: list[str] = ["http://localhost:5173"]

    archive_directory: Path = BACKEND_DIR / "storage" / "archives"
    upload_directory: Path = BACKEND_DIR / "storage" / "uploads"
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
    @property
    def ingestion_heartbeat_interval_seconds(self) -> int:
        return int(
            self.ingestion_lease_seconds
            * self.ingestion_heartbeat_ratio
        )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
