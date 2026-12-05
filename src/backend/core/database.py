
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


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    """Open a database connection for one operation."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")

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

        # Schema migrations
        db.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (1, datetime('now'))
        """)

        db.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, applied_at)
            VALUES (2, datetime('now'))
        """)
