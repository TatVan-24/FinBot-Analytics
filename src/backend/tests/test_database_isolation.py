import sqlite3

import pytest


def test_backend_database_path_is_isolated(isolate_backend_database):
    import core.database as backend_database

    assert backend_database.DATABASE_PATH == isolate_backend_database
    assert backend_database.DATABASE_PATH.exists() is False


def test_direct_connections_to_local_and_product_databases_are_blocked():
    from shared.database_paths import get_runtime_paths

    protected_paths = (
        get_runtime_paths("local").backend_database,
        get_runtime_paths("local").rag_database,
        get_runtime_paths("prod").backend_database,
        get_runtime_paths("prod").rag_database,
        get_runtime_paths("test").backend_database,
        get_runtime_paths("test").rag_database,
    )
    for path in protected_paths:
        with pytest.raises(RuntimeError, match="Blocked test access"):
            sqlite3.connect(path)
