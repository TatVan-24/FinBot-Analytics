from typing import Any

from core.database import get_db


class AnalysisRunRepository:
    """Database operations for model analysis runs."""

    def create(self, analysis: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO analysis_runs (
                    id, owner_id, dataset_id, analysis_type,
                    model_name, model_version, parameters_json,
                    status, result_json, result_storage_key,
                    error_message, created_at, completed_at
                )
                VALUES (
                    :id, :owner_id, :dataset_id, :analysis_type,
                    :model_name, :model_version, :parameters_json,
                    :status, :result_json, :result_storage_key,
                    :error_message, :created_at, :completed_at
                )
                """,
                analysis,
            )

            row = db.execute(
                """
                SELECT * FROM analysis_runs
                WHERE id = ? AND owner_id = ?
                """,
                (analysis["id"], analysis["owner_id"]),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        analysis_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM analysis_runs
                WHERE id = ? AND owner_id = ?
                """,
                (analysis_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        dataset_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT * FROM analysis_runs
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if dataset_id:
            query += " AND dataset_id = ?"
            params.append(dataset_id)

        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def update_status(
        self,
        analysis_id: str,
        owner_id: str,
        status: str,
        updated_result_json: str | None = None,
        result_storage_key: str | None = None,
        error_message: str | None = None,
        completed_at: str | None = None,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE analysis_runs
                SET
                    status = ?,
                    result_json = ?,
                    result_storage_key = ?,
                    error_message = ?,
                    completed_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    status.lower(),
                    updated_result_json,
                    result_storage_key,
                    error_message,
                    completed_at,
                    analysis_id,
                    owner_id,
                ),
            )

            return cursor.rowcount > 0