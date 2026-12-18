
import sqlite3

import pytest

import core.database as database
from core.database import init_db


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "test.db",
    )
    return database.DATABASE_PATH


def insert_namespace(db, namespace_id="ns-001"):
    db.execute(
        """
        INSERT INTO rag_namespaces (
            id, name, active_generation_id,
            created_at, updated_at
        )
        VALUES (?, ?, NULL, ?, ?)
        """,
        (namespace_id, namespace_id, "now", "now"),
    )


def insert_generation(
    db,
    generation_id,
    namespace_id="ns-001",
    status="building",
):
    db.execute(
        """
        INSERT INTO rag_index_generations (
            id, namespace_id, status,
            compatibility_json, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            generation_id,
            namespace_id,
            status,
            '{"compatibility_id": "test"}',
            "now",
            "now",
        ),
    )


def test_fresh_database_creates_rag_control_plane(isolated_db):
    init_db()

    with database.get_db() as db:
        tables = {
            row["name"]
            for row in db.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            )
        }

        assert "rag_namespaces" in tables
        assert "rag_index_generations" in tables

        migration = db.execute(
            """
            SELECT 1 FROM schema_migrations
            WHERE version = 8
            """
        ).fetchone()

        assert migration is not None


def test_v7_upgrade_preserves_existing_data(isolated_db):
    init_db()

    with database.get_db() as db:
        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension,
                content_type, size_bytes, storage_key,
                status, created_at, updated_at
            )
            VALUES (
                'doc-001', 'user-001', 'test.txt', 'txt',
                'text/plain', 10, 'uploads/test.txt',
                'ready', 'now', 'now'
            )
            """
        )

        # Simulate a database whose schema is at v7.
        db.execute("DROP TABLE rag_index_generations")
        db.execute("DROP TABLE rag_namespaces")
        db.execute(
            "DELETE FROM schema_migrations WHERE version = 8"
        )

    init_db()

    with database.get_db() as db:
        document = db.execute(
            "SELECT * FROM documents WHERE id = 'doc-001'"
        ).fetchone()

        assert document is not None
        assert document["status"] == "ready"

        assert db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 8"
        ).fetchone() is not None


def test_init_db_is_idempotent(isolated_db):
    init_db()
    init_db()

    with database.get_db() as db:
        count = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM schema_migrations
            WHERE version = 8
            """
        ).fetchone()["total"]

        assert count == 1


def test_active_pointer_requires_existing_generation(isolated_db):
    init_db()

    with database.get_db() as db:
        with pytest.raises(sqlite3.IntegrityError):
            insert_namespace(db)

            db.execute(
                """
                UPDATE rag_namespaces
                SET active_generation_id = ?
                WHERE id = ?
                """,
                ("missing-generation", "ns-001"),
            )


def test_active_pointer_cannot_reference_another_namespace(
    isolated_db,
):
    init_db()

    with database.get_db() as db:
        insert_namespace(db, "ns-001")
        insert_namespace(db, "ns-002")
        insert_generation(db, "gen-001", "ns-001")

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                UPDATE rag_namespaces
                SET active_generation_id = ?
                WHERE id = ?
                """,
                ("gen-001", "ns-002"),
            )


def test_namespace_allows_only_one_active_generation(isolated_db):
    init_db()

    with database.get_db() as db:
        insert_namespace(db)
        insert_generation(db, "gen-001", status="active")

        with pytest.raises(sqlite3.IntegrityError):
            insert_generation(db, "gen-002", status="active")
