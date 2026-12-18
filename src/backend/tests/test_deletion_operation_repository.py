import sqlite3

import pytest

from core.database import get_db, init_db


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    import core.database as database

    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "migration_test.db",
    )
    init_db()
    return database


def test_v10_dataset_provenance_and_analysis_run_fk(isolated_db):
    with get_db() as db:
        dataset_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(datasets)").fetchall()
        }

        assert {
            "source_filename",
            "source_sha256",
            "source_purged_at",
        }.issubset(dataset_columns)

        dataset_fks = db.execute(
            "PRAGMA foreign_key_list(datasets)"
        ).fetchall()
        assert dataset_fks == []

        analysis_fks = db.execute(
            "PRAGMA foreign_key_list(analysis_runs)"
        ).fetchall()

        assert any(
            row["table"] == "datasets"
            and row["from"] == "dataset_id"
            and row["to"] == "id"
            for row in analysis_fks
        )

        operation_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(deletion_operations)"
            ).fetchall()
        }

        assert {
            "id",
            "owner_id",
            "document_id",
            "status",
            "attempt",
            "created_at",
            "updated_at",
        }.issubset(operation_columns)

        assert db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 10"
        ).fetchone() is not None


def test_v10_is_idempotent_and_preserves_dataset_and_analysis_run(
    isolated_db,
):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO datasets (
                id, owner_id, document_id, name, source_type,
                schema_json, row_count, metadata_json,
                data_storage_key, created_at, updated_at,
                source_filename, source_sha256, source_purged_at
            )
            VALUES (
                'dataset-1', 'owner-1', 'historical-doc-1', 'Dataset',
                'csv', '{}', 10, '{}', NULL, '2026-01-01', '2026-01-01',
                'source.csv', 'sha256-value', NULL
            )
            """
        )

        db.execute(
            """
            INSERT INTO analysis_runs (
                id, owner_id, dataset_id, analysis_type,
                model_name, model_version, parameters_json, status,
                result_json, result_storage_key, error_message,
                created_at, completed_at
            )
            VALUES (
                'run-1', 'owner-1', 'dataset-1', 'summary',
                'model', NULL, '{}', 'completed',
                '{"ok": true}', NULL, NULL,
                '2026-01-02', '2026-01-02'
            )
            """
        )

    # Re-running initialization must not rebuild or erase v10 data.
    init_db()

    with get_db() as db:
        dataset = db.execute(
            "SELECT * FROM datasets WHERE id = 'dataset-1'"
        ).fetchone()
        analysis_run = db.execute(
            "SELECT * FROM analysis_runs WHERE id = 'run-1'"
        ).fetchone()

        assert dataset["document_id"] == "historical-doc-1"
        assert dataset["source_filename"] == "source.csv"
        assert dataset["source_sha256"] == "sha256-value"
        assert analysis_run["dataset_id"] == "dataset-1"
        assert analysis_run["result_json"] == '{"ok": true}'


def test_analysis_run_still_restricts_dataset_deletion(isolated_db):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO datasets (
                id, owner_id, document_id, name, source_type,
                created_at, updated_at
            )
            VALUES (
                'dataset-1', 'owner-1', 'historical-doc-1',
                'Dataset', 'csv', '2026-01-01', '2026-01-01'
            )
            """
        )

        db.execute(
            """
            INSERT INTO analysis_runs (
                id, owner_id, dataset_id, analysis_type,
                model_name, created_at
            )
            VALUES (
                'run-1', 'owner-1', 'dataset-1',
                'summary', 'model', '2026-01-02'
            )
            """
        )

        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "DELETE FROM datasets WHERE id = 'dataset-1'"
            )