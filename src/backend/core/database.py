
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


BACKEND_DIR = Path(__file__).resolve().parents[1]

DATABASE_PATH = Path(
    os.getenv(
        "DATABASE_PATH",
        str(BACKEND_DIR / "data" / "app.db"),
    )
)

def create_connection() -> sqlite3.Connection:
    """Create and configure a SQLite connection without managing its lifecycle."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=10,
    )

    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection
    except Exception:
        connection.close()
        raise

@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Open a database connection for one operation."""
    connection = create_connection()

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def init_db() -> None:
    """Create database tables and indexes if they do not exist."""
    with get_db() as db:
        db.execute("PRAGMA journal_mode = WAL")

        db.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
        """)

        # Documents table
        db.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_extension TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
                storage_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'uploaded'
                    CHECK (
                        status IN (
                            'uploaded',
                            'processing',
                            'ready',
                            'failed'
                        )
                    ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_documents_owner_created
            ON documents(owner_id, created_at DESC)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_documents_owner_status
            ON documents(owner_id, status)
        """)

        # Reports table
        db.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'completed')),
                summary TEXT NOT NULL DEFAULT '',
                html TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_reports_owner_updated
            ON reports(owner_id, updated_at DESC)
        """)

        # Migration v3: distinguish Notes and Reports
        report_columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(reports)"
            ).fetchall()
        }

        if "type" not in report_columns:
            db.execute("""
                ALTER TABLE reports
                ADD COLUMN type TEXT NOT NULL DEFAULT 'REPORT'
                CHECK (type IN ('NOTE', 'REPORT'))
            """)

        db.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (3, datetime('now'))
        """)

        # Migration v4: introduce Tasks, Artifacts and Artifact Versions
        migration_v4 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 4"
        ).fetchone()

        if migration_v4 is None:
            # 1. Tasks: one record per user request
            db.execute("""
                CREATE TABLE tasks (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    request TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            status IN (
                                'pending',
                                'running',
                                'waiting_confirmation',
                                'completed',
                                'partially_completed',
                                'failed',
                                'cancelled'
                            )
                        ),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE INDEX idx_tasks_owner_created
                ON tasks(owner_id, created_at DESC)
            """)

            # 2. Artifacts: stable identity of Notes and Reports
            db.execute("""
                CREATE TABLE artifacts (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    type TEXT NOT NULL
                        CHECK (type IN ('NOTE', 'REPORT')),
                    status TEXT NOT NULL DEFAULT 'draft'
                        CHECK (status IN ('draft', 'completed')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE INDEX idx_artifacts_owner_updated
                ON artifacts(owner_id, updated_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_artifacts_owner_type
                ON artifacts(owner_id, type)
            """)

            # 3. Artifact Versions: immutable content snapshots
            db.execute("""
                CREATE TABLE artifact_versions (
                    id TEXT PRIMARY KEY,
                    artifact_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL
                        CHECK (version_number >= 1),
                    task_id TEXT,
                    summary TEXT NOT NULL DEFAULT '',
                    html TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,

                    FOREIGN KEY (artifact_id)
                        REFERENCES artifacts(id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (task_id)
                        REFERENCES tasks(id)
                        ON DELETE RESTRICT,

                    UNIQUE (artifact_id, version_number)
                )
            """)

            db.execute("""
                CREATE INDEX idx_artifact_versions_artifact
                ON artifact_versions(
                    artifact_id,
                    version_number DESC
                )
            """)

            db.execute("""
                CREATE INDEX idx_artifact_versions_task
                ON artifact_versions(task_id)
            """)

            # 4. Migrate existing Reports and Notes into Artifacts
            db.execute("""
                INSERT INTO artifacts (
                    id,
                    owner_id,
                    title,
                    category,
                    type,
                    status,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    owner_id,
                    title,
                    category,
                    type,
                    status,
                    created_at,
                    updated_at
                FROM reports
            """)

            # Every existing artifact starts at version 1.
            # task_id is NULL because these records predate Tasks.
            db.execute("""
                INSERT INTO artifact_versions (
                    id,
                    artifact_id,
                    version_number,
                    task_id,
                    summary,
                    html,
                    created_at
                )
                SELECT
                    id || ':v1',
                    id,
                    1,
                    NULL,
                    summary,
                    html,
                    created_at
                FROM reports
            """)

            # Record migration only after all operations succeed.
            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (4, datetime('now'))
            """)


        # Migration v5: introduce Conversations and Messages
        migration_v5 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 5"
        ).fetchone()

        if migration_v5 is None:
            # 1. Conversations: one conversation belongs to one user.
            db.execute("""
                CREATE TABLE conversations (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT 'New conversation',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE INDEX idx_conversations_owner_updated
                ON conversations(owner_id, updated_at DESC)
            """)

            # 2. Messages: messages belong to a conversation.
            db.execute("""
                CREATE TABLE messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL
                        CHECK (role IN ('user', 'assistant', 'system')),
                    content TEXT NOT NULL,
                    attachments TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',

                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(id)
                        ON DELETE CASCADE
                )
            """)

            db.execute("""
                CREATE INDEX idx_messages_conversation_created
                ON messages(conversation_id, created_at ASC)
            """)

            # Record migration only after all operations succeed.
            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (5, datetime('now'))
            """)

        # Migration v6: one continuous conversation per user + context segments.
        migration_v6 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 6"
        ).fetchone()

        if migration_v6 is None:
            # Preserve all messages while consolidating any legacy duplicate
            # conversations into the oldest conversation for each owner.
            owners = db.execute(
                "SELECT DISTINCT owner_id FROM conversations"
            ).fetchall()
            for owner in owners:
                rows = db.execute(
                    "SELECT id, created_at, updated_at FROM conversations "
                    "WHERE owner_id = ? ORDER BY created_at ASC, rowid ASC",
                    (owner["owner_id"],),
                ).fetchall()
                if len(rows) > 1:
                    canonical_id = rows[0]["id"]
                    latest_updated = max(row["updated_at"] for row in rows)
                    for duplicate in rows[1:]:
                        db.execute(
                            "UPDATE messages SET conversation_id = ? WHERE conversation_id = ?",
                            (canonical_id, duplicate["id"]),
                        )
                        db.execute(
                            "DELETE FROM conversations WHERE id = ?",
                            (duplicate["id"],),
                        )
                    db.execute(
                        "UPDATE conversations SET updated_at = ? WHERE id = ?",
                        (latest_updated, canonical_id),
                    )

            db.execute("""
                CREATE TABLE context_segments (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    sequence_number INTEGER NOT NULL CHECK (sequence_number >= 1),
                    title TEXT NOT NULL DEFAULT 'New working context',
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'closed')),
                    summary TEXT NOT NULL DEFAULT '',
                    carryover_summary TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    UNIQUE (conversation_id, sequence_number)
                )
            """)

            message_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "segment_id" not in message_columns:
                db.execute("ALTER TABLE messages ADD COLUMN segment_id TEXT")

            conversations = db.execute(
                "SELECT id, created_at FROM conversations"
            ).fetchall()
            for conversation in conversations:
                segment_id = f"{conversation['id']}:segment:1"
                db.execute(
                    "INSERT INTO context_segments "
                    "(id, conversation_id, sequence_number, title, status, started_at) "
                    "VALUES (?, ?, 1, 'Initial context', 'active', ?)",
                    (segment_id, conversation["id"], conversation["created_at"]),
                )
                db.execute(
                    "UPDATE messages SET segment_id = ? WHERE conversation_id = ?",
                    (segment_id, conversation["id"]),
                )

            db.execute("""
                CREATE UNIQUE INDEX idx_conversations_one_per_owner
                ON conversations(owner_id)
            """)
            db.execute("""
                CREATE UNIQUE INDEX idx_context_segments_one_active
                ON context_segments(conversation_id)
                WHERE status = 'active'
            """)
            db.execute("""
                CREATE INDEX idx_messages_segment_created
                ON messages(segment_id, created_at ASC)
            """)
            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (6, datetime('now'))
            """)

        # Migration v7: introduce Knowledge Ingestion and Analysis data model.
        migration_v7 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 7"
        ).fetchone()

        if migration_v7 is None:
            # Parent composite keys enforce ownership consistency.
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_id_owner
                ON documents(id, owner_id)
            """)

            # 1. Datasets: structured data extracted from Documents.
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
                CREATE INDEX idx_datasets_owner_created
                ON datasets(owner_id, created_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_datasets_document
                ON datasets(document_id)
            """)

            # 2. Ingestion Jobs: track individual processing tasks.
            db.execute("""
                CREATE TABLE ingestion_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued'
                        CHECK (
                            status IN (
                                'queued',
                                'running',
                                'succeeded',
                                'failed'
                            )
                        ),
                    attempt INTEGER NOT NULL DEFAULT 0
                        CHECK (attempt >= 0),
                    error_message TEXT,
                    started_at TEXT,
                    completed_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,

                    FOREIGN KEY (document_id, owner_id)
                        REFERENCES documents(id, owner_id)
                        ON DELETE RESTRICT
                )
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_jobs_owner_status
                ON ingestion_jobs(owner_id, status)
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_jobs_document
                ON ingestion_jobs(document_id)
            """)

            # 3. Chunks: extracted content and citation metadata.
            db.execute("""
                CREATE TABLE chunks (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL
                        CHECK (chunk_index >= 0),
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    token_count INTEGER
                        CHECK (token_count IS NULL OR token_count >= 0),
                    created_at TEXT NOT NULL,

                    UNIQUE (document_id, chunk_index),

                    FOREIGN KEY (document_id, owner_id)
                        REFERENCES documents(id, owner_id)
                        ON DELETE RESTRICT
                )
            """)

            db.execute("""
                CREATE INDEX idx_chunks_document
                ON chunks(document_id, chunk_index)
            """)

            db.execute("""
                CREATE INDEX idx_chunks_owner
                ON chunks(owner_id)
            """)

            # 4. Analysis Runs: persist model execution history.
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
                CREATE INDEX idx_analysis_runs_owner_created
                ON analysis_runs(owner_id, created_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_analysis_runs_dataset
                ON analysis_runs(dataset_id, created_at DESC)
            """)

            # Record migration only after all operations succeed.
            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (7, datetime('now'))
            """)

        # Schema migrations
        db.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (1, datetime('now'))
        """)

        db.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (2, datetime('now'))
        """)

        # Migration v8: introduce RAG namespace and generation control plane.
        migration_v8 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 8"
        ).fetchone()

        if migration_v8 is None:
            # 1. Logical namespace: Backend owns the active generation pointer.
            db.execute("""
                CREATE TABLE rag_namespaces (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    active_generation_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,

                    FOREIGN KEY (id, active_generation_id)
                        REFERENCES rag_index_generations(namespace_id, id)
                        ON DELETE RESTRICT
                )
            """)

            # 2. Generation control-plane metadata.
            db.execute("""
                CREATE TABLE rag_index_generations (
                    id TEXT PRIMARY KEY,
                    namespace_id TEXT NOT NULL,
                    status TEXT NOT NULL
                        CHECK (
                            status IN (
                                'building',
                                'validating',
                                'ready',
                                'active',
                                'retired',
                                'failed'
                            )
                        ),
                    compatibility_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    activated_at TEXT,
                    retired_at TEXT,

                    UNIQUE (namespace_id, id),

                    FOREIGN KEY (namespace_id)
                        REFERENCES rag_namespaces(id)
                        ON DELETE RESTRICT
                )
            """)

            db.execute("""
                CREATE INDEX idx_rag_generations_namespace_status
                ON rag_index_generations(namespace_id, status)
            """)

            db.execute("""
                CREATE INDEX idx_rag_generations_namespace_created
                ON rag_index_generations(namespace_id, created_at DESC)
            """)

            db.execute("""
                CREATE UNIQUE INDEX idx_rag_generations_one_active
                ON rag_index_generations(namespace_id)
                WHERE status = 'active'
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (8, datetime('now'))
            """)

        # Migration v9: introduce shared document locks.
        migration_v9 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 9"
        ).fetchone()

        if migration_v9 is None:
            db.execute("""
                CREATE TABLE document_locks (
                    document_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    lock_token TEXT NOT NULL UNIQUE,

                    purpose TEXT NOT NULL
                        CHECK (
                            purpose IN (
                                'confirmation',
                                'execution'
                            )
                        ),

                    expires_at TEXT,
                    operation_id TEXT UNIQUE,
                    created_at TEXT NOT NULL,

                    CHECK (
                        (
                            purpose = 'confirmation'
                            AND expires_at IS NOT NULL
                            AND operation_id IS NULL
                        )
                        OR
                        (
                            purpose = 'execution'
                            AND expires_at IS NULL
                            AND operation_id IS NOT NULL
                        )
                    ),

                    FOREIGN KEY (document_id, owner_id)
                        REFERENCES documents(id, owner_id)
                        ON DELETE CASCADE
                )
            """)

            db.execute("""
                CREATE INDEX idx_document_locks_owner
                ON document_locks(owner_id)
            """)

            db.execute("""
                CREATE INDEX idx_document_locks_expiry
                ON document_locks(expires_at)
                WHERE purpose = 'confirmation'
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (9, datetime('now'))
            """)

        # Migration v10: preserve Dataset provenance independently
        # from the lifecycle of its source Document.
        migration_v10 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 10"
        ).fetchone()

        if migration_v10 is None:
            # Preserve both tables' data before rebuilding their schemas.
            # analysis_runs is temporarily removed because it references datasets.
            db.execute("""
                CREATE TEMP TABLE _v10_datasets_backup AS
                SELECT
                    d.*,
                    documents.filename AS source_filename,
                    NULL AS source_sha256,
                    NULL AS source_purged_at
                FROM datasets AS d
                LEFT JOIN documents
                    ON documents.id = d.document_id
                   AND documents.owner_id = d.owner_id
            """)

            db.execute("""
                CREATE TEMP TABLE _v10_analysis_runs_backup AS
                SELECT * FROM analysis_runs
            """)

            db.execute("DROP TABLE analysis_runs")
            db.execute("DROP TABLE datasets")

            # Recreate Datasets without a hard FK to Documents.
            # document_id remains as a historical source reference.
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
                    source_filename TEXT,
                    source_sha256 TEXT,
                    source_purged_at TEXT,

                    UNIQUE (id, owner_id)
                )
            """)

            db.execute("""
                INSERT INTO datasets (
                    id,
                    owner_id,
                    document_id,
                    name,
                    source_type,
                    schema_json,
                    row_count,
                    metadata_json,
                    data_storage_key,
                    created_at,
                    updated_at,
                    source_filename,
                    source_sha256,
                    source_purged_at
                )
                SELECT
                    id,
                    owner_id,
                    document_id,
                    name,
                    source_type,
                    schema_json,
                    row_count,
                    metadata_json,
                    data_storage_key,
                    created_at,
                    updated_at,
                    source_filename,
                    source_sha256,
                    source_purged_at
                FROM _v10_datasets_backup
            """)

            db.execute("""
                CREATE INDEX idx_datasets_owner_created
                ON datasets(owner_id, created_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_datasets_document
                ON datasets(document_id)
            """)

            # Recreate Analysis Runs with its original Dataset ownership FK.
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
                INSERT INTO analysis_runs (
                    id,
                    owner_id,
                    dataset_id,
                    analysis_type,
                    model_name,
                    model_version,
                    parameters_json,
                    status,
                    result_json,
                    result_storage_key,
                    error_message,
                    created_at,
                    completed_at
                )
                SELECT
                    id,
                    owner_id,
                    dataset_id,
                    analysis_type,
                    model_name,
                    model_version,
                    parameters_json,
                    status,
                    result_json,
                    result_storage_key,
                    error_message,
                    created_at,
                    completed_at
                FROM _v10_analysis_runs_backup
            """)

            db.execute("""
                CREATE INDEX idx_analysis_runs_owner_created
                ON analysis_runs(owner_id, created_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_analysis_runs_dataset
                ON analysis_runs(dataset_id, created_at DESC)
            """)

            db.execute("DROP TABLE _v10_datasets_backup")
            db.execute("DROP TABLE _v10_analysis_runs_backup")

            # A confirmed deletion becomes a persistent operation.
            # document_id is intentionally logical, not an FK:
            # the operation must survive deletion of the Document row.
            db.execute("""
                CREATE TABLE deletion_operations (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            status IN (
                                'pending',
                                'running',
                                'completed',
                                'failed'
                            )
                        ),
                    attempt INTEGER NOT NULL DEFAULT 0
                        CHECK (attempt >= 0),
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT
                )
            """)

            db.execute("""
                CREATE INDEX idx_deletion_operations_owner_created
                ON deletion_operations(owner_id, created_at DESC)
            """)

            db.execute("""
                CREATE INDEX idx_deletion_operations_document
                ON deletion_operations(document_id, created_at DESC)
            """)

            # Fail the migration rather than silently preserve broken FKs.
            foreign_key_errors = db.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if foreign_key_errors:
                raise sqlite3.IntegrityError(
                    "Foreign key violations detected during migration v10"
                )

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (10, datetime('now'))
            """)

        # Migration v11: user-level Documents admission gate.
        migration_v11 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 11"
        ).fetchone()

        if migration_v11 is None:
            db.execute("""
                CREATE TABLE user_document_gates (
                    owner_id TEXT PRIMARY KEY,
                    operation_id TEXT NOT NULL UNIQUE,
                    state TEXT NOT NULL
                        CHECK (state IN ('draining', 'fenced')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE INDEX idx_user_document_gates_operation
                ON user_document_gates(operation_id)
            """)

            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            if "admitted_operation_id" not in job_columns:
                db.execute("""
                    ALTER TABLE ingestion_jobs
                    ADD COLUMN admitted_operation_id TEXT
                """)

            db.execute("""
                CREATE INDEX idx_ingestion_jobs_admission
                ON ingestion_jobs(
                    owner_id,
                    admitted_operation_id,
                    status
                )
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (11, datetime('now'))
            """)

        # Migration v12: add ingestion job claim identity.
        migration_v12 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 12"
        ).fetchone()

        if migration_v12 is None:
            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            if "claim_generation" not in job_columns:
                db.execute("""
                    ALTER TABLE ingestion_jobs
                    ADD COLUMN claim_generation INTEGER NOT NULL
                        DEFAULT 0
                        CHECK (claim_generation >= 0)
                """)

            if "claim_id" not in job_columns:
                db.execute("""
                    ALTER TABLE ingestion_jobs
                    ADD COLUMN claim_id TEXT
                """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (12, datetime('now'))
            """)


        # Migration v13: add ingestion job lease expiration.
        migration_v13 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 13"
        ).fetchone()

        if migration_v13 is None:
            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            if "lease_expires_at" not in job_columns:
                db.execute("""
                    ALTER TABLE ingestion_jobs
                    ADD COLUMN lease_expires_at TEXT
                """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (13, datetime('now'))
            """)

        # Migration v14: add atomic Stage 1 completion checkpoint.
        migration_v14 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 14"
        ).fetchone()

        if migration_v14 is None:
            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            if "stage1_completed_at" not in job_columns:
                db.execute("""
                    ALTER TABLE ingestion_jobs
                    ADD COLUMN stage1_completed_at TEXT
                """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (14, datetime('now'))
            """)

        # Migration v15: persist terminal ingestion failure metadata.
        migration_v15 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 15"
        ).fetchone()

        if migration_v15 is None:
            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            terminal_error_columns = {
                "error_code": "TEXT",
                "failed_stage": "TEXT",
                "failed_at": "TEXT",
                "failed_by": "TEXT",
            }

            for column_name, column_type in terminal_error_columns.items():
                if column_name not in job_columns:
                    db.execute(
                        f"ALTER TABLE ingestion_jobs "
                        f"ADD COLUMN {column_name} {column_type}"
                    )

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (15, datetime('now'))
            """)

        # Migration v16: transactional ingestion authorization outbox.
        migration_v16 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 16"
        ).fetchone()

        if migration_v16 is None:
            db.execute("""
                CREATE TABLE IF NOT EXISTS ingestion_authorization_outbox (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL
                        CHECK (event_type IN ('claim', 'renew')),
                    job_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    claim_generation INTEGER NOT NULL,
                    claim_id TEXT NOT NULL,
                    lease_expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    delivered_at TEXT
                )
            """)

            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_ingestion_auth_outbox_pending
                ON ingestion_authorization_outbox(sequence)
                WHERE delivered_at IS NULL
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (16, datetime('now'))
            """)


        # Migration v17: allow authorization revocation events.
        migration_v17 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 17"
        ).fetchone()

        if migration_v17 is None:
            outbox_exists = db.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'ingestion_authorization_outbox'
                """
            ).fetchone()

            if outbox_exists is not None:
                db.execute(
                    """
                    DROP INDEX IF EXISTS idx_ingestion_auth_outbox_pending
                    """
                )

                db.execute(
                    """
                    ALTER TABLE ingestion_authorization_outbox
                    RENAME TO ingestion_authorization_outbox_v16
                    """
                )

                db.execute("""
                    CREATE TABLE ingestion_authorization_outbox (
                        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                        event_type TEXT NOT NULL
                            CHECK (
                                event_type IN ('claim', 'renew', 'revoke')
                            ),
                        job_id TEXT NOT NULL,
                        owner_id TEXT NOT NULL,
                        claim_generation INTEGER NOT NULL,
                        claim_id TEXT NOT NULL,
                        lease_expires_at TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        delivered_at TEXT
                    )
                """)

                db.execute("""
                    INSERT INTO ingestion_authorization_outbox (
                        sequence,
                        event_type,
                        job_id,
                        owner_id,
                        claim_generation,
                        claim_id,
                        lease_expires_at,
                        created_at,
                        delivered_at
                    )
                    SELECT
                        sequence,
                        event_type,
                        job_id,
                        owner_id,
                        claim_generation,
                        claim_id,
                        lease_expires_at,
                        created_at,
                        delivered_at
                    FROM ingestion_authorization_outbox_v16
                """)

                db.execute(
                    "DROP TABLE ingestion_authorization_outbox_v16"
                )

                db.execute("""
                    CREATE INDEX idx_ingestion_auth_outbox_pending
                    ON ingestion_authorization_outbox(sequence)
                    WHERE delivered_at IS NULL
                """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (17, datetime('now'))
            """)

        # Migration v18: batch ingestion with fixed generation binding.
        migration_v18 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 18"
        ).fetchone()

        if migration_v18 is None:
            # 1. Batches: at most one active batch per namespace.
            db.execute("""
                CREATE TABLE ingestion_batches (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    namespace_id TEXT NOT NULL,
                    generation_id TEXT NOT NULL,
                    status TEXT NOT NULL
                        CHECK (
                            status IN (
                                'provisioning',
                                'queued',
                                'processing',
                                'finalizing',
                                'completed',
                                'failed'
                            )
                        ),
                    compatibility_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    error_message TEXT
                )
            """)

            db.execute("""
                CREATE UNIQUE INDEX idx_ingestion_batches_active_namespace
                ON ingestion_batches(namespace_id)
                WHERE status IN (
                    'provisioning',
                    'queued',
                    'processing',
                    'finalizing',
                    'failed'
                )
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_batches_owner_status
                ON ingestion_batches(owner_id, status)
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_batches_generation
                ON ingestion_batches(generation_id)
            """)

            # 2. Batch membership: explicit snapshot of selected documents.
            db.execute("""
                CREATE TABLE ingestion_batch_documents (
                    batch_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            status IN ('pending', 'indexed', 'failed')
                        ),
                    indexed_at TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (batch_id, document_id),
                    UNIQUE (document_id),
                    FOREIGN KEY (batch_id)
                        REFERENCES ingestion_batches(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (document_id)
                        REFERENCES documents(id)
                        ON DELETE RESTRICT,
                    FOREIGN KEY (job_id)
                        REFERENCES ingestion_jobs(id)
                        ON DELETE RESTRICT
                )
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_batch_documents_batch
                ON ingestion_batch_documents(batch_id)
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_batch_documents_job
                ON ingestion_batch_documents(job_id)
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_batch_documents_owner
                ON ingestion_batch_documents(owner_id)
            """)

            # 3. Jobs: bind to a batch and a fixed generation.
            #    Legacy jobs keep NULL and stay unclaimable.
            job_columns = {
                row["name"]
                for row in db.execute(
                    "PRAGMA table_info(ingestion_jobs)"
                ).fetchall()
            }

            if "batch_id" not in job_columns:
                db.execute(
                    "ALTER TABLE ingestion_jobs ADD COLUMN batch_id TEXT"
                )

            if "generation_id" not in job_columns:
                db.execute(
                    "ALTER TABLE ingestion_jobs ADD COLUMN generation_id TEXT"
                )

            db.execute("""
                CREATE INDEX idx_ingestion_jobs_batch
                ON ingestion_jobs(batch_id)
            """)

            db.execute("""
                CREATE INDEX idx_ingestion_jobs_generation
                ON ingestion_jobs(generation_id)
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (18, datetime('now'))
            """)

        # Migration v19: one retrieval run per user message.
        migration_v19 = db.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 19"
        ).fetchone()

        if migration_v19 is None:
            db.execute("""
                CREATE TABLE retrieval_runs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    message_id TEXT NOT NULL UNIQUE,
                    generation_id TEXT,
                    status TEXT NOT NULL
                        CHECK (status IN ('completed', 'failed')),
                    results_json TEXT NOT NULL,
                    error_code TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (message_id)
                        REFERENCES messages(id)
                        ON DELETE CASCADE
                )
            """)

            db.execute("""
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (19, datetime('now'))
            """)
