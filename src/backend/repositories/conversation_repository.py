from typing import Any

from core.database import get_db


class ConversationRepository:
    """Database operations for conversations."""

    def create(self, conversation: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO conversations (
                    id, owner_id, title, created_at, updated_at
                )
                VALUES (
                    :id, :owner_id, :title, :created_at, :updated_at
                )
                """,
                conversation,
            )

            row = db.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (conversation["id"],),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        conversation_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM conversations
                WHERE id = ? AND owner_id = ?
                """,
                (conversation_id, owner_id),
            ).fetchone()

            return dict(row) if row else None


    def get_by_owner(self, owner_id: str) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                "SELECT * FROM conversations WHERE owner_id = ?",
                (owner_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_by_owner(
        self,
        owner_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT * FROM conversations
                WHERE owner_id = ?
                ORDER BY updated_at DESC
                LIMIT ? OFFSET ?
                """,
                (owner_id, limit, offset),
            ).fetchall()

            return [dict(row) for row in rows]

    def update_updated_at(
        self,
        conversation_id: str,
        updated_at: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE conversations
                SET updated_at = ?
                WHERE id = ?
                """,
                (updated_at, conversation_id),
            )

            return cursor.rowcount > 0

    def delete(
        self,
        conversation_id: str,
        owner_id: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM conversations
                WHERE id = ? AND owner_id = ?
                """,
                (conversation_id, owner_id),
            )

            return cursor.rowcount > 0

    def count_by_owner(self, owner_id: str) -> int:
        with get_db() as db:
            row = db.execute(
                """
                SELECT COUNT(*) AS total
                FROM conversations
                WHERE owner_id = ?
                """,
                (owner_id,),
            ).fetchone()

            return row["total"]