from typing import Any

from core.database import get_db


class DatasetRepository:
    """Database operations for structured datasets."""

    def create(self, dataset: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO datasets (
                    id, owner_id, document_id, name, source_type,
                    schema_json, row_count, metadata_json,
                    data_storage_key, created_at, updated_at
                )
                VALUES (
                    :id, :owner_id, :document_id, :name, :source_type,
                    :schema_json, :row_count, :metadata_json,
                    :data_storage_key, :created_at, :updated_at
                )
                """,
                dataset,
            )

            row = db.execute(
                """
                SELECT * FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset["id"], dataset["owner_id"]),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        dataset_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        document_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT * FROM datasets
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if document_id:
            query += " AND document_id = ?"
            params.append(document_id)

        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def delete(
        self,
        dataset_id: str,
        owner_id: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset_id, owner_id),
            )

            return cursor.rowcount > 0