"""RAG test isolation: never open persistent local, test, or product DBs."""

import os
import sqlite3
from pathlib import Path
from urllib.parse import unquote

import pytest

os.environ["DB_ENV"] = "test"


def _normalize_path(value):
    if not isinstance(value, (str, Path)) or str(value) == ":memory:":
        return None
    raw = str(value)
    if raw.startswith("file:"):
        raw = unquote(raw[5:].split("?", 1)[0])
    try:
        return Path(raw).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


@pytest.fixture(autouse=True)
def isolate_rag_database(tmp_path, monkeypatch):
    from rag.indexing import store
    from shared.database_paths import protected_database_paths

    test_index = tmp_path / "index.db"
    monkeypatch.setattr(store, "DEFAULT_INDEX_DB", test_index)
    protected = protected_database_paths()
    original_connect = sqlite3.connect

    def guarded_connect(database, *args, **kwargs):
        candidate = _normalize_path(database)
        if candidate in protected:
            raise RuntimeError(
                f"Blocked test access to a non-test database: {candidate}."
            )
        return original_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", guarded_connect)
    yield test_index
