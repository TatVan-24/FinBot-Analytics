import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from core.database import get_db


class RetrievalRunRepository:
    """One retrieval record per user message. Chunk text is never stored here."""

    def create(
        self,
        *,
        owner_id: str,
        conversation_id: str,
        message_id: str,
        status: str,
        generation_id: str | None = None,
        results: list[dict[str, Any]] | None = None,
        error_code: str | None = None,
    ) -> None:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO retrieval_runs (
                    id, owner_id, conversation_id, message_id, generation_id,
                    status, results_json, error_code, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()), owner_id, conversation_id, message_id,
                    generation_id, status, json.dumps(results or []),
                    error_code, datetime.now(timezone.utc).isoformat(),
                ),
            )

    def get_by_message(
        self, conversation_id: str, message_id: str, owner_id: str
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM retrieval_runs
                WHERE conversation_id = ? AND message_id = ? AND owner_id = ?
                """,
                (conversation_id, message_id, owner_id),
            ).fetchone()
        return dict(row) if row else None
