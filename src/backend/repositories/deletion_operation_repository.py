from typing import Any

from core.database import get_db


class DeletionOperationRepository:
    """Persistent deletion operations and atomic lock promotion."""

    def create_and_promote_lock(
        self,
        operation_id: str,
        document_id: str,
        owner_id: str,
        lock_token: str,
        now: str,
    ) -> dict[str, Any] | None:
        """
        Atomically promote a valid confirmation lock and create an operation.

        Returns None when the supplied lock is missing, expired, or does not
        match the document, owner, and token.

        If operation creation fails, the lock promotion is rolled back.
        """
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            cursor = db.execute(
                """
                UPDATE document_locks
                SET
                    purpose = 'execution',
                    expires_at = NULL,
                    operation_id = ?
                WHERE document_id = ?
                  AND owner_id = ?
                  AND lock_token = ?
                  AND purpose = 'confirmation'
                  AND expires_at > ?
                """,
                (
                    operation_id,
                    document_id,
                    owner_id,
                    lock_token,
                    now,
                ),
            )

            if cursor.rowcount != 1:
                return None

            db.execute(
                """
                INSERT INTO deletion_operations (
                    id,
                    owner_id,
                    document_id,
                    status,
                    attempt,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, 'pending', 0, ?, ?)
                """,
                (
                    operation_id,
                    owner_id,
                    document_id,
                    now,
                    now,
                ),
            )

            row = db.execute(
                """
                SELECT *
                FROM deletion_operations
                WHERE id = ? AND owner_id = ?
                """,
                (operation_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def get_by_id(
        self,
        operation_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT *
                FROM deletion_operations
                WHERE id = ? AND owner_id = ?
                """,
                (operation_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list_by_owner(
        self,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT *
                FROM deletion_operations
                WHERE owner_id = ?
                ORDER BY created_at DESC
                """,
                (owner_id,),
            ).fetchall()

            return [dict(row) for row in rows]