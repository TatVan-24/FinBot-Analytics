
from typing import Any

from core.database import get_db


class DocumentRepository:
    """Database operations for document metadata."""

    def create(self, document: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO documents (
                    id,
                    owner_id,
                    filename,
                    file_extension,
                    content_type,
                    size_bytes,
                    storage_key,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (
                    :id,
                    :owner_id,
                    :filename,
                    :file_extension,
                    :content_type,
                    :size_bytes,
                    :storage_key,
                    :status,
                    :created_at,
                    :updated_at
                )
                """,
                document,
            )

            row = db.execute(
                "SELECT * FROM documents WHERE id = ?",
                (document["id"],),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        document_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM documents
                WHERE id = ? AND owner_id = ?
                """,
                (document_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        search: str | None = None,
        file_extension: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT * FROM documents
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if search:
            query += " AND filename LIKE ?"
            params.append(f"%{search}%")

        if file_extension:
            query += " AND file_extension = ?"
            params.append(file_extension.lower())

        if status:
            query += " AND status = ?"
            params.append(status.lower())

        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def delete(
        self,
        document_id: str,
        owner_id: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM documents
                WHERE id = ? AND owner_id = ?
                """,
                (document_id, owner_id),
            )

            return cursor.rowcount > 0

    def update_status(
        self,
        document_id: str,
        owner_id: str,
        status: str,
        updated_at: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE documents
                SET status = ?, updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (status, updated_at, document_id, owner_id),
            )

            return cursor.rowcount > 0