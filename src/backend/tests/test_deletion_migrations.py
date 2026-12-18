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


def test_migrates_existing_v9_data_to_v10(isolated_db):
    """
    Simulate a real v9 database containing existing records,
    then verify that init_db upgrades it without data loss.
    """
    with get_db() as db:
        # Create a source Document.
        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension,
                content_type, size_bytes, storage_key,
                status, created_at, updated_at
            )
            VALUES (
                'doc-v9', 'owner-1', 'financial-data.csv', '.csv',
                'text/csv', 100, 'uploads/doc-v9',
                'ready', '2026-01-01', '2026-01-01'
            )
            """
        )

        # Create Dataset and Analysis Run using the v10 schema.
        # We will rebuild these tables into their original v9 schemas below.
        db.execute(
            """
            INSERT INTO datasets (
                id, owner_id, document_id, name, source_type,
                schema_json, row_count, metadata_json,
                data_storage_key, created_at, updated_at
            )
            VALUES (
                'dataset-v9', 'owner-1', 'doc-v9', 'Financial Dataset',
                'csv', '{"columns": ["price"]}', 100, '{}',
                'datasets/dataset-v9',
                '2026-01-02', '2026-01-02'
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
                'run-v9', 'owner-1', 'dataset-v9', 'summary',
                'test-model', '1.0', '{}', 'completed',
                '{"summary": "preserved"}', 'results/run-v9',
                NULL, '2026-01-03', '2026-01-03'
            )
            """
        )

        # Back up Analysis Runs before rebuilding the v9 Dataset schema.
        db.execute("""
            CREATE TEMP TABLE _test_analysis_backup AS
            SELECT * FROM analysis_runs
        """)

        db.execute("DROP TABLE analysis_runs")
        db.execute("DROP TABLE datasets")

        # Recreate the exact v9 Dataset schema, including its Document FK.
        db.execute("""
            CREATE TABLE datasets (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                document_id TEXT NOT NULL,
                name TEXT NOT NULL,
                source_type TEXT NOT NULL,
                schema_json TEXT NOT NULL DEFAULT '{}',
                row_count INTEGER NOT NULL DEFAULT 0
                    CHECK (row_count >= 0),
                metadata_json TEXT NOT NULL DEFAULT '{}',
                data_storage_key TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                UNIQUE (id, owner_id),

                FOREIGN KEY (document_id, owner_id)
                    REFERENCES documents(id, owner_id)
                    ON DELETE RESTRICT
            )
        """)

        db.execute("""
            INSERT INTO datasets (
                id, owner_id, document_id, name, source_type,
                schema_json, row_count, metadata_json,
                data_storage_key, created_at, updated_at
            )
            VALUES (
                'dataset-v9', 'owner-1', 'doc-v9', 'Financial Dataset',
                'csv', '{"columns": ["price"]}', 100, '{}',
                'datasets/dataset-v9',
                '2026-01-02', '2026-01-02'
            )
        """)

        db.execute("""
            CREATE INDEX idx_datasets_owner_created
            ON datasets(owner_id, created_at DESC)
        """)

        db.execute("""
            CREATE INDEX idx_datasets_document
            ON datasets(document_id)
        """)

        # Restore Analysis Runs with its original v9 FK to Dataset.
        db.execute("""
            CREATE TABLE analysis_runs (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                dataset_id TEXT NOT NULL,
                analysis_type TEXT NOT NULL,
                model_name TEXT NOT NULL,
                model_version TEXT,
                parameters_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (
                        status IN (
                            'pending',
                            'running',
                            'completed',
                            'failed'
                        )
                    ),
                result_json TEXT,
                result_storage_key TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT,

                FOREIGN KEY (dataset_id, owner_id)
                    REFERENCES datasets(id, owner_id)
                    ON DELETE RESTRICT
            )
        """)

        db.execute("""
            INSERT INTO analysis_runs
            SELECT * FROM _test_analysis_backup
        """)

        db.execute("DROP TABLE _test_analysis_backup")

        db.execute("""
            CREATE INDEX idx_analysis_runs_owner_created
            ON analysis_runs(owner_id, created_at DESC)
        """)

        db.execute("""
            CREATE INDEX idx_analysis_runs_dataset
            ON analysis_runs(dataset_id, created_at DESC)
        """)

        # Return the migration marker and schema to version 9.
        db.execute("DROP TABLE deletion_operations")
        db.execute(
            "DELETE FROM schema_migrations WHERE version = 10"
        )

    # Run the actual v9 -> v10 migration.
    init_db()

    with get_db() as db:
        dataset = db.execute(
            """
            SELECT *
            FROM datasets
            WHERE id = 'dataset-v9'
            """
        ).fetchone()

        analysis_run = db.execute(
            """
            SELECT *
            FROM analysis_runs
            WHERE id = 'run-v9'
            """
        ).fetchone()

        assert dataset is not None
        assert dataset["document_id"] == "doc-v9"
        assert dataset["name"] == "Financial Dataset"
        assert dataset["row_count"] == 100
        assert dataset["source_filename"] == "financial-data.csv"
        assert dataset["source_sha256"] is None
        assert dataset["source_purged_at"] is None

        assert analysis_run is not None
        assert analysis_run["dataset_id"] == "dataset-v9"
        assert analysis_run["status"] == "completed"
        assert analysis_run["result_json"] == '{"summary": "preserved"}'
        assert analysis_run["result_storage_key"] == "results/run-v9"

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
            for row in analysis_fks
        )

        assert db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 10"
        ).fetchone() is not None

        assert db.execute(
            "SELECT COUNT(*) FROM deletion_operations"
        ).fetchone()[0] == 0

    # A second initialization must not alter migrated data.
    init_db()

    with get_db() as db:
        dataset = db.execute(
            "SELECT * FROM datasets WHERE id = 'dataset-v9'"
        ).fetchone()

        assert dataset["source_filename"] == "financial-data.csv"
        assert dataset["document_id"] == "doc-v9"
