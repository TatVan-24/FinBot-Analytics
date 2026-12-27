"""Environment-tagged paths for application-owned persistent resources.

DB_ENV is the single environment selector shared by Backend and RAG:
- local: developer data
- prod: product data
- test: isolated test data (tests should still override with tmp_path)
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "src" / "backend"
RAG_ROOT = PROJECT_ROOT / "src" / "rag"


class DatabaseEnvironmentSettings(BaseSettings):
    db_env: Literal["local", "prod", "test"] = "local"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@dataclass(frozen=True)
class RuntimePaths:
    environment: Literal["local", "prod", "test"]
    backend_database: Path
    rag_database: Path
    upload_directory: Path
    archive_directory: Path


def get_runtime_paths(environment: str | None = None) -> RuntimePaths:
    """Resolve every persistent resource from DB_ENV (or explicit env)."""
    selected = (
        DatabaseEnvironmentSettings().db_env
        if environment is None
        else environment
    )
    if selected not in {"local", "prod", "test"}:
        raise ValueError(
            f"Unsupported DB_ENV={selected!r}; expected 'local', 'prod', or 'test'."
        )

    backend_data = BACKEND_ROOT / "data"
    rag_data = RAG_ROOT / "data"

    if selected == "local":
        backend_name, rag_name = "app.db", "index.db"
        storage_root = BACKEND_ROOT / "storage"
    elif selected == "prod":
        backend_name, rag_name = "prod_app.db", "prod_index.db"
        storage_root = BACKEND_ROOT / "prod_storage"
    else:
        backend_name, rag_name = "test_app.db", "test_index.db"
        storage_root = BACKEND_ROOT / "test_storage"

    return RuntimePaths(
        environment=selected,
        backend_database=backend_data / backend_name,
        rag_database=rag_data / rag_name,
        upload_directory=storage_root / "uploads",
        archive_directory=storage_root / "archives",
    )


def protected_database_paths() -> frozenset[Path]:
    """Return all persistent DB paths; tests must use per-test temporary files."""
    return frozenset(
        path.resolve()
        for environment in ("local", "prod", "test")
        for path in (
            get_runtime_paths(environment).backend_database,
            get_runtime_paths(environment).rag_database,
        )
    )
