"""Global safety boundary for backend test database access.

Every test gets an isolated backend SQLite database. Direct attempts to open
any persistent local, test, or product database are rejected as well.
"""

from pathlib import Path
import os
import sqlite3
from urllib.parse import unquote

import pytest

# Test processes must never inherit a developer or product DB selection.
os.environ["DB_ENV"] = "test"


def _normalized_sqlite_path(database: object) -> Path | None:
    if not isinstance(database, (str, Path)):
        return None

    raw = str(database)
    if raw == ":memory:":
        return None

    # sqlite3 accepts URI filenames when uri=True. Normalize the common
    # file:<path>?mode=... form before comparing it with the protected path.
    if raw.startswith("file:"):
        raw = unquote(raw[5:].split("?", 1)[0])

    try:
        return Path(raw).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


@pytest.fixture(autouse=True)
def isolate_backend_database(tmp_path, monkeypatch):
    """Give each backend test private backend, RAG, and storage resources."""
    import core.database as backend_database
    from core.config import get_settings
    from rag.indexing import store as rag_store
    from shared.database_paths import protected_database_paths

    isolated_database = tmp_path / "backend" / "app.db"
    isolated_index = tmp_path / "rag" / "index.db"
    monkeypatch.setattr(backend_database, "DATABASE_PATH", isolated_database)
    monkeypatch.setattr(rag_store, "DEFAULT_INDEX_DB", isolated_index)

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_directory", tmp_path / "uploads")
    monkeypatch.setattr(settings, "archive_directory", tmp_path / "archives")

    protected = protected_database_paths()
    original_connect = sqlite3.connect

    def guarded_connect(database, *args, **kwargs):
        candidate = _normalized_sqlite_path(database)
        if candidate in protected:
            raise RuntimeError(
                "Blocked test access to a non-test database: "
                f"{candidate}. Tests must use tmp_path."
            )
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", guarded_connect)
    assert isolated_database.resolve() not in protected
    assert isolated_index.resolve() not in protected
    yield isolated_database
