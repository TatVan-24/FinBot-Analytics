from typing import Any

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    INGESTION_JOB_CLAIM_TRANSITIONS,
    RepositoryResult,
    check_document_write_access,
)


class IngestionJobRepository:
    """Database operations for ingestion jobs."""

    def create(
        self,
        job: dict[str, Any],
        now: str,
    ) -> RepositoryResult[dict[str, Any]]:
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            blocked_status = check_document_write_access(
                db=db,
                document_id=job["document_id"],
                owner_id=job["owner_id"],
                now=now,
            )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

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
                SELECT *
                FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job["id"], job["owner_id"]),
            ).fetchone()

            return RepositoryResult(
                status=DocumentWriteStatus.CREATED,
                data=dict(row),
            )

    def get_by_id(
        self,
        job_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT *
                FROM ingestion_jobs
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
            SELECT *
            FROM ingestion_jobs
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
        document_id: str,
        status: str,
        expected_status: str,
        updated_at: str,
        now: str,
        error_message: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        increment_attempt: bool = False,
        claim_transitions: frozenset[tuple[str, str]] = (
            INGESTION_JOB_CLAIM_TRANSITIONS
        ),
    ) -> RepositoryResult[dict[str, Any]]:
        target_status = status.lower()
        current_status = expected_status.lower()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT id, document_id
                FROM ingestion_jobs
                WHERE id = ?
                  AND owner_id = ?
                  AND document_id = ?
                  AND status = ?
                """,
                (
                    job_id,
                    owner_id,
                    document_id,
                    current_status,
                ),
            ).fetchone()

            if job is None:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            transition = (current_status, target_status)

            if transition in claim_transitions:
                blocked_status = check_document_write_access(
                    db=db,
                    document_id=document_id,
                    owner_id=owner_id,
                    now=now,
                )

                if blocked_status is not None:
                    return RepositoryResult(status=blocked_status)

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
                WHERE id = ?
                  AND owner_id = ?
                  AND document_id = ?
                  AND status = ?
                """,
                (
                    target_status,
                    error_message,
                    started_at,
                    completed_at,
                    1 if increment_attempt else 0,
                    updated_at,
                    job_id,
                    owner_id,
                    document_id,
                    current_status,
                ),
            )

            if cursor.rowcount != 1:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            row = db.execute(
                """
                SELECT *
                FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()

            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=dict(row),
            )