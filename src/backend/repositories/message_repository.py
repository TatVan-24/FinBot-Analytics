
from dataclasses import dataclass
from enum import Enum
from typing import Any

from core.database import get_db

PROCESSING_GATE_CLOSED = "processing_gate_closed"

class MessageWriteStatus(str, Enum):
    CREATED = "created"
    CONVERSATION_NOT_FOUND = "conversation_not_found"
    DOCUMENT_NOT_FOUND = "document_not_found"
    DOCUMENT_LOCKED = "document_locked"
    ACTIVE_CONTEXT_NOT_FOUND = "active_context_not_found"
    PROCESSING_GATE_CLOSED = "processing_gate_closed"


@dataclass(frozen=True)
class MessageWriteResult:
    status: MessageWriteStatus
    message: dict[str, Any] | None = None


class MessageRepository:
    """Database operations for conversation messages."""

    def create_in_active_segment(
        self,
        message: dict[str, Any],
        owner_id: str,
        attachment_document_ids: list[str],
        now: str,
    ) -> MessageWriteResult:
        """
        Validate dependencies and create a message atomically.

        The SQLite write transaction serializes this operation against
        document-lock acquisition and other writers in the same database.
        """
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            conversation = db.execute(
                """
                SELECT id
                FROM conversations
                WHERE id = ? AND owner_id = ?
                """,
                (message["conversation_id"], owner_id),
            ).fetchone()

            if conversation is None:
                return MessageWriteResult(
                    status=MessageWriteStatus.CONVERSATION_NOT_FOUND
                )

            active_jobs = db.execute(
                """
                SELECT COUNT(*) AS total
                FROM ingestion_jobs
                WHERE owner_id = ?
                AND status IN ('queued', 'running')
                """,
                (owner_id,),
            ).fetchone()["total"]

            if active_jobs > 0:
                return MessageWriteResult(
                    status=MessageWriteStatus.PROCESSING_GATE_CLOSED
                )            

            for document_id in attachment_document_ids:
                document = db.execute(
                    """
                    SELECT id
                    FROM documents
                    WHERE id = ? AND owner_id = ?
                    """,
                    (document_id, owner_id),
                ).fetchone()

                if document is None:
                    return MessageWriteResult(
                        status=MessageWriteStatus.DOCUMENT_NOT_FOUND
                    )

                # Confirmation locks are valid only before expires_at.
                # Execution locks remain active until explicitly released.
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

                active_lock = db.execute(
                    """
                    SELECT 1
                    FROM document_locks
                    WHERE document_id = ?
                      AND owner_id = ?
                    """,
                    (document_id, owner_id),
                ).fetchone()

                if active_lock is not None:
                    return MessageWriteResult(
                        status=MessageWriteStatus.DOCUMENT_LOCKED
                    )

            active = db.execute(
                """
                SELECT id
                FROM context_segments
                WHERE conversation_id = ? AND status = 'active'
                """,
                (message["conversation_id"],),
            ).fetchone()

            if active is None:
                return MessageWriteResult(
                    status=MessageWriteStatus.ACTIVE_CONTEXT_NOT_FOUND
                )

            payload = {
                **message,
                "segment_id": active["id"],
            }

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
                """
                UPDATE conversations
                SET updated_at = ?
                WHERE id = ?
                """,
                (message["created_at"], message["conversation_id"]),
            )

            row = db.execute(
                "SELECT * FROM messages WHERE id = ?",
                (message["id"],),
            ).fetchone()

            return MessageWriteResult(
                status=MessageWriteStatus.CREATED,
                message=dict(row),
            )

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

    def get_processing_gate_status(self, owner_id: str) -> dict[str, Any]:
        with get_db() as db:
            row = db.execute(
                """
                SELECT COUNT(*) AS active_job_count
                FROM ingestion_jobs
                WHERE owner_id = ?
                AND status IN ('queued', 'running')
                """,
                (owner_id,),
            ).fetchone()

        active_job_count = int(row["active_job_count"])

        return {
            "is_locked": active_job_count > 0,
            "active_job_count": active_job_count,
        }