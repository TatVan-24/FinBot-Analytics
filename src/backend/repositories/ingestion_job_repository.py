from typing import Any

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    INGESTION_JOB_CLAIM_TRANSITIONS,
    INGESTION_JOB_TRANSITIONS,
    IngestionJobStatus,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_user_document_gate,
    resolve_now,
)


class IngestionJobRepository:
    """Database operations for ingestion jobs."""

    def create(
        self,
        job: dict[str, Any],
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        if job["status"].lower() != IngestionJobStatus.QUEUED.value:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            # No new job may be admitted after the owner-level gate closes.
            if check_user_document_gate(db, job["owner_id"]) is not None:
                return RepositoryResult(
                    status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                )

            blocked_status = check_document_write_access(
                db=db,
                document_id=job["document_id"],
                owner_id=job["owner_id"],
                now=resolve_now(now),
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
        now: str | None = None,
        error_message: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        increment_attempt: bool = False,
    ) -> RepositoryResult[dict[str, Any]]:
        target_status = status.lower()
        current_status = expected_status.lower()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT id, admitted_operation_id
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

            if transition not in INGESTION_JOB_TRANSITIONS:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            gate = check_user_document_gate(db, owner_id)

            if gate is not None:
                # Only jobs captured by the admission snapshot may progress.
                if gate["state"] == "fenced":
                    return RepositoryResult(
                        status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                    )

                if job["admitted_operation_id"] != gate["operation_id"]:
                    return RepositoryResult(
                        status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                    )

                # During draining, a pre-T queued job may still be claimed.
                # A pre-T running job may finish normally.
            elif transition in INGESTION_JOB_CLAIM_TRANSITIONS:
                blocked_status = check_document_write_access(
                    db=db,
                    document_id=document_id,
                    owner_id=owner_id,
                    now=resolve_now(now),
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

            # Once every pre-T job is terminal, hard-fence the owner.
            if gate is not None:
                remaining = db.execute(
                    """
                    SELECT 1
                    FROM ingestion_jobs
                    WHERE owner_id = ?
                      AND admitted_operation_id = ?
                      AND status IN ('queued', 'running')
                    LIMIT 1
                    """,
                    (owner_id, gate["operation_id"]),
                ).fetchone()

                if remaining is None:
                    db.execute(
                        """
                        UPDATE user_document_gates
                        SET state = 'fenced', updated_at = ?
                        WHERE owner_id = ?
                          AND operation_id = ?
                          AND state = 'draining'
                        """,
                        (
                            updated_at,
                            owner_id,
                            gate["operation_id"],
                        ),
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

    def delete_by_document(
        self,
        document_id: str,
        owner_id: str,
        operation_id: str,
    ) -> RepositoryResult[int]:
        """Delete historical jobs only after the owner gate is fenced."""
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            authorized = db.execute(
                """
                SELECT 1
                FROM user_document_gates AS g
                JOIN document_locks AS l
                  ON l.owner_id = g.owner_id
                 AND l.operation_id = g.operation_id
                WHERE g.owner_id = ?
                  AND g.operation_id = ?
                  AND g.state = 'fenced'
                  AND l.document_id = ?
                  AND l.purpose = 'execution'
                """,
                (owner_id, operation_id, document_id),
            ).fetchone()
            if authorized is None:
                return RepositoryResult(
                    status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                )

            cursor = db.execute(
                "DELETE FROM ingestion_jobs WHERE document_id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=cursor.rowcount,
            )
