from typing import Any

from core.database import get_db


class DeletionOperationRepository:
    """Persistent deletion lifecycle and atomic execution finalization."""

    def create_and_promote_lock(
        self,
        operation_id: str,
        document_id: str,
        owner_id: str,
        lock_token: str,
        now: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            active_gate = db.execute(
                "SELECT 1 FROM user_document_gates WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()
            if active_gate is not None:
                return None

            cursor = db.execute(
                """
                UPDATE document_locks
                SET purpose = 'execution', expires_at = NULL, operation_id = ?
                WHERE document_id = ? AND owner_id = ?
                  AND lock_token = ? AND purpose = 'confirmation'
                  AND expires_at > ?
                """,
                (operation_id, document_id, owner_id, lock_token, now),
            )
            if cursor.rowcount != 1:
                return None

            db.execute(
                """
                INSERT INTO deletion_operations (
                    id, owner_id, document_id, status, attempt,
                    created_at, updated_at
                ) VALUES (?, ?, ?, 'pending', 0, ?, ?)
                """,
                (operation_id, owner_id, document_id, now, now),
            )

            active_jobs = db.execute(
                """
                SELECT 1 FROM ingestion_jobs
                WHERE owner_id = ? AND status IN ('queued', 'running')
                LIMIT 1
                """,
                (owner_id,),
            ).fetchone()
            gate_state = "draining" if active_jobs else "fenced"

            db.execute(
                """
                INSERT INTO user_document_gates (
                    owner_id, operation_id, state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (owner_id, operation_id, gate_state, now, now),
            )

            if active_jobs:
                db.execute(
                    """
                    UPDATE ingestion_jobs
                    SET admitted_operation_id = ?
                    WHERE owner_id = ? AND status IN ('queued', 'running')
                    """,
                    (operation_id, owner_id),
                )

            row = db.execute(
                "SELECT * FROM deletion_operations WHERE id = ? AND owner_id = ?",
                (operation_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def get_by_id(
        self, operation_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                "SELECT * FROM deletion_operations WHERE id = ? AND owner_id = ?",
                (operation_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def list_by_owner(self, owner_id: str) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                "SELECT * FROM deletion_operations WHERE owner_id = ? ORDER BY created_at DESC",
                (owner_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def list_ready_to_resume(self) -> list[dict[str, Any]]:
        """Pending operations whose drain has finished (failed ones stay manual)."""
        with get_db() as db:
            rows = db.execute(
                """
                SELECT ops.id, ops.owner_id FROM deletion_operations AS ops
                JOIN user_document_gates AS gates
                ON gates.operation_id = ops.id AND gates.owner_id = ops.owner_id
                WHERE ops.status = 'pending' AND gates.state = 'fenced'
                ORDER BY ops.created_at ASC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_gate(self, owner_id: str, operation_id: str) -> dict | None:
        with get_db() as db:
            row = db.execute(
                "SELECT * FROM user_document_gates WHERE owner_id = ? AND operation_id = ?",
                (owner_id, operation_id),
            ).fetchone()
            return dict(row) if row else None

    def start_attempt(
        self, operation_id: str, owner_id: str, now: str
    ) -> dict[str, Any] | None:
        """Start or retry an operation only after all admitted jobs are fenced."""
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            operation = db.execute(
                "SELECT * FROM deletion_operations WHERE id = ? AND owner_id = ?",
                (operation_id, owner_id),
            ).fetchone()
            if operation is None or operation["status"] not in {"pending", "failed"}:
                return None

            gate = db.execute(
                """
                SELECT state FROM user_document_gates
                WHERE owner_id = ? AND operation_id = ?
                """,
                (owner_id, operation_id),
            ).fetchone()
            if gate is None or gate["state"] != "fenced":
                return None

            lock = db.execute(
                """
                SELECT 1 FROM document_locks
                WHERE document_id = ? AND owner_id = ?
                  AND operation_id = ? AND purpose = 'execution'
                """,
                (operation["document_id"], owner_id, operation_id),
            ).fetchone()
            if lock is None:
                return None

            db.execute(
                """
                UPDATE deletion_operations
                SET status = 'running', attempt = attempt + 1,
                    error_message = NULL, started_at = ?, completed_at = NULL,
                    updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (now, now, operation_id, owner_id),
            )
            row = db.execute(
                "SELECT * FROM deletion_operations WHERE id = ? AND owner_id = ?",
                (operation_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def mark_failed(
        self, operation_id: str, owner_id: str, error_message: str, now: str
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE deletion_operations
                SET status = 'failed', error_message = ?, updated_at = ?
                WHERE id = ? AND owner_id = ? AND status = 'running'
                """,
                (error_message[:2000], now, operation_id, owner_id),
            )
            return cursor.rowcount == 1

    def complete_and_release(
        self,
        operation_id: str,
        document_id: str,
        owner_id: str,
        source_sha256: str,
        now: str,
    ) -> bool:
        """Atomically persist provenance, remove metadata and reopen the owner gate."""
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            operation = db.execute(
                """
                SELECT 1 FROM deletion_operations
                WHERE id = ? AND document_id = ? AND owner_id = ?
                  AND status = 'running'
                """,
                (operation_id, document_id, owner_id),
            ).fetchone()
            if operation is None:
                return False

            gate = db.execute(
                """
                SELECT 1 FROM user_document_gates
                WHERE owner_id = ? AND operation_id = ? AND state = 'fenced'
                """,
                (owner_id, operation_id),
            ).fetchone()
            lock = db.execute(
                """
                SELECT 1 FROM document_locks
                WHERE document_id = ? AND owner_id = ?
                  AND operation_id = ? AND purpose = 'execution'
                """,
                (document_id, owner_id, operation_id),
            ).fetchone()
            if gate is None or lock is None:
                return False

            db.execute(
                """
                UPDATE datasets
                SET source_sha256 = ?, source_purged_at = ?, updated_at = ?
                WHERE document_id = ? AND owner_id = ?
                """,
                (source_sha256, now, now, document_id, owner_id),
            )
            db.execute(
                "DELETE FROM documents WHERE id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
            db.execute(
                """
                UPDATE deletion_operations
                SET status = 'completed', error_message = NULL,
                    completed_at = ?, updated_at = ?
                WHERE id = ? AND owner_id = ? AND status = 'running'
                """,
                (now, now, operation_id, owner_id),
            )
            db.execute(
                "DELETE FROM user_document_gates WHERE owner_id = ? AND operation_id = ?",
                (owner_id, operation_id),
            )
            db.execute(
                "DELETE FROM document_locks WHERE document_id = ? AND owner_id = ? AND operation_id = ?",
                (document_id, owner_id, operation_id),
            )
            return True
