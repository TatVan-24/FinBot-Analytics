from typing import Any

from core.database import get_db


class MessageRepository:
    """Database operations for conversation messages."""

    def create_in_active_segment(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Atomically bind a new message to whichever context is active."""
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT id FROM context_segments "
                "WHERE conversation_id = ? AND status = 'active'",
                (message["conversation_id"],),
            ).fetchone()
            if active is None:
                return None

            payload = {**message, "segment_id": active["id"]}
            db.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, segment_id, role, content,
                    attachments, created_at, metadata
                ) VALUES (
                    :id, :conversation_id, :segment_id, :role, :content,
                    :attachments, :created_at, :metadata
                )
                """,
                payload,
            )
            db.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (message["created_at"], message["conversation_id"]),
            )
            row = db.execute(
                "SELECT * FROM messages WHERE id = ?", (message["id"],)
            ).fetchone()
            return dict(row)

    def create(self, message: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO messages (
                    id,
                    conversation_id,
                    segment_id,
                    role,
                    content,
                    attachments,
                    created_at,
                    metadata
                )
                VALUES (
                    :id,
                    :conversation_id,
                    :segment_id,
                    :role,
                    :content,
                    :attachments,
                    :created_at,
                    :metadata
                )
                """,
                message,
            )

            row = db.execute(
                "SELECT * FROM messages WHERE id = ?",
                (message["id"],),
            ).fetchone()

            return dict(row)

    def list_by_conversation(
        self,
        conversation_id: str,
        limit: int | None = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        with get_db() as db:
            if limit is None:
                rows = db.execute(
                    """
                    SELECT * FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC, rowid ASC
                    """,
                    (conversation_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    """
                    SELECT * FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC, rowid ASC
                    LIMIT ? OFFSET ?
                    """,
                    (conversation_id, limit, offset),
                ).fetchall()

            return [dict(row) for row in rows]

    def count_by_conversation(self, conversation_id: str) -> int:
        with get_db() as db:
            row = db.execute(
                """
                SELECT COUNT(*) AS total
                FROM messages
                WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()

            return row["total"]