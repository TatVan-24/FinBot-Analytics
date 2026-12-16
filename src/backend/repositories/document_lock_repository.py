import sqlite3
from typing import Any

from core.database import get_db


class DocumentLockRepository:
    """Shared SQLite coordination for document lifecycle locks."""

    def acquire_confirmation_lock(
        self,
        document_id: str,
        owner_id: str,
        lock_token: str,
        now: str,
        expires_at: str,
    ) -> dict[str, Any] | None:
        """
        Acquire a confirmation lock if the document exists,
        belongs to the owner, and has no active lock.

        Expired confirmation locks may be reclaimed.
        Execution locks are never reclaimed by this method.
        """
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            db.execute(
                """
                DELETE FROM document_locks
                WHERE document_id = ?
                  AND owner_id = ?
                  AND purpose = 'confirmation'
                  AND expires_at <= ?
                """,
                (document_id, owner_id, now),
            )

            cursor = db.execute(
                """
                INSERT INTO document_locks (
                    document_id,
                    owner_id,
                    lock_token,
                    purpose,
                    expires_at,
                    operation_id,
                    created_at
                )
                SELECT
                    ?,
                    ?,
                    ?,
                    'confirmation',
                    ?,
                    NULL,
                    ?
                WHERE EXISTS (
                    SELECT 1
                    FROM documents
                    WHERE id = ?
                      AND owner_id = ?
                )
                  AND NOT EXISTS (
                    SELECT 1
                    FROM user_document_gates
                    WHERE owner_id = ?
                )
                ON CONFLICT(document_id) DO NOTHING
                """,
                (
                    document_id,
                    owner_id,
                    lock_token,
                    expires_at,
                    now,
                    document_id,
                    owner_id,
                    owner_id,
                ),
            )

            if cursor.rowcount != 1:
                return None

            row = db.execute(
                """
                SELECT *
                FROM document_locks
                WHERE document_id = ?
                  AND owner_id = ?
                  AND lock_token = ?
                """,
                (document_id, owner_id, lock_token),
            ).fetchone()

            return dict(row) if row else None

    def release_confirmation_lock(
        self,
        document_id: str,
        owner_id: str,
        lock_token: str,
    ) -> bool:
        """Release only a confirmation lock; execution locks are protected."""
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM document_locks
                WHERE document_id = ? AND owner_id = ?
                  AND lock_token = ? AND purpose = 'confirmation'
                """,
                (document_id, owner_id, lock_token),
            )
            return cursor.rowcount == 1

    def get_active_lock(
        self,
        document_id: str,
        owner_id: str,
        now: str,
    ) -> dict[str, Any] | None:
        """
        Return an active lock.

        Expired confirmation locks are removed atomically.
        Execution locks remain active regardless of elapsed time.
        """
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            db.execute(
                """
                DELETE FROM document_locks
                WHERE document_id = ?
                  AND owner_id = ?
                  AND purpose = 'confirmation'
                  AND expires_at <= ?
                """,
                (document_id, owner_id, now),
            )

            row = db.execute(
                """
                SELECT *
                FROM document_locks
                WHERE document_id = ?
                  AND owner_id = ?
                """,
                (document_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def promote_to_execution_lock(
        self,
        document_id: str,
        owner_id: str,
        lock_token: str,
        operation_id: str,
        now: str,
    ) -> bool:
        """
        Promote an unexpired confirmation lock to an execution lock.

        The matching token is mandatory.
        Execution locks have no confirmation TTL.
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

            return cursor.rowcount == 1

    def release_lock(
        self,
        document_id: str,
        owner_id: str,
        lock_token: str,
    ) -> bool:
        """
        Release a lock only when its token matches.

        The caller is responsible for ensuring that an execution
        workflow has reached a state where releasing is safe.
        """
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM document_locks
                WHERE document_id = ?
                  AND owner_id = ?
                  AND lock_token = ?
                """,
                (document_id, owner_id, lock_token),
            )

            return cursor.rowcount == 1

    def release_expired_confirmation_locks(
        self,
        now: str,
    ) -> int:
        """Remove all expired confirmation locks."""
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM document_locks
                WHERE purpose = 'confirmation'
                  AND expires_at <= ?
                """,
                (now,),
            )

            return cursor.rowcount