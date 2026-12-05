from typing import Any

from core.database import get_db


class ChunkRepository:
    """Database operations for document chunks."""

    def create_many(
        self,
        chunks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not chunks:
            return []

        with get_db() as db:
            db.executemany(
                """
                INSERT INTO chunks (
                    id, owner_id, document_id, chunk_index,
                    content, metadata_json, token_count, created_at
                )
                VALUES (
                    :id, :owner_id, :document_id, :chunk_index,
                    :content, :metadata_json, :token_count, :created_at
                )
                """,
                chunks,
            )

            document_id = chunks[0]["document_id"]
            owner_id = chunks[0]["owner_id"]

            rows = db.execute(
                """
                SELECT * FROM chunks
                WHERE document_id = ? AND owner_id = ?
                ORDER BY chunk_index ASC
                """,
                (document_id, owner_id),
            ).fetchall()

            return [dict(row) for row in rows]

    def get_by_document(
        self,
        document_id: str,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT * FROM chunks
                WHERE document_id = ? AND owner_id = ?
                ORDER BY chunk_index ASC
                """,
                (document_id, owner_id),
            ).fetchall()

            return [dict(row) for row in rows]

    def delete_by_document(
        self,
        document_id: str,
        owner_id: str,
    ) -> int:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM chunks
                WHERE document_id = ? AND owner_id = ?
                """,
                (document_id, owner_id),
            )

            return cursor.rowcount