from typing import Any

from core.database import get_db


class IngestionJobRepository:
    """Database operations for ingestion jobs."""

    def create(self, job: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO ingestion_jobs (
                    id, owner_id, document_id, job_type, status,
                    attempt, error_message, started_at, completed_at,
                    created_at, updated_at
                )
                VALUES (
                    :id, :owner_id, :document_id, :job_type, :status,
                    :attempt, :error_message, :started_at, :completed_at,
                    :created_at, :updated_at
                )
                """,
                job,
            )

            row = db.execute(
                """
                SELECT * FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job["id"], job["owner_id"]),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        job_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        document_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT * FROM ingestion_jobs
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if document_id:
            query += " AND document_id = ?"
            params.append(document_id)

        if status:
            query += " AND status = ?"
            params.append(status.lower())

        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def update_status(
        self,
        job_id: str,
        owner_id: str,
        status: str,
        updated_at: str,
        error_message: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        increment_attempt: bool = False,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE ingestion_jobs
                SET
                    status = ?,
                    error_message = ?,
                    started_at = COALESCE(?, started_at),
                    completed_at = ?,
                    attempt = attempt + ?,
                    updated_at = ?
                WHERE id = ? AND owner_id = ?
                """,
                (
                    status.lower(),
                    error_message,
                    started_at,
                    completed_at,
                    1 if increment_attempt else 0,
                    updated_at,
                    job_id,
                    owner_id,
                ),
            )

            return cursor.rowcount > 0