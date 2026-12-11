from typing import Any, Sequence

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

    def get_by_ids(
        self,
        chunk_ids: Sequence[str],
        owner_id: str,
    ) -> list[dict[str, Any]]:
        """Get chunks by IDs while enforcing document ownership."""

        ordered_ids = list(dict.fromkeys(chunk_ids))

        if not ordered_ids:
            return []

        rows_by_id: dict[str, dict[str, Any]] = {}

        # Stay below SQLite's common 999 bind-parameter limit.
        batch_size = 900

        with get_db() as db:
            for start in range(0, len(ordered_ids), batch_size):
                batch = ordered_ids[start:start + batch_size]
                placeholders = ",".join("?" for _ in batch)

                rows = db.execute(
                    f"""
                    SELECT c.*
                    FROM chunks AS c
                    INNER JOIN documents AS d
                        ON d.id = c.document_id
                        AND d.owner_id = c.owner_id
                    WHERE c.owner_id = ?
                        AND d.owner_id = ?
                        AND c.id IN ({placeholders})
                    """,
                    [owner_id, owner_id, *batch],
                ).fetchall()

                for row in rows:
                    rows_by_id[row["id"]] = dict(row)

        # Preserve Retrieval's ranking order.
        return [
            rows_by_id[chunk_id]
            for chunk_id in ordered_ids
            if chunk_id in rows_by_id
        ]