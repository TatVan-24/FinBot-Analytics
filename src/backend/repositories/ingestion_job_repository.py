
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4
import builtins
from core.config import get_settings
from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    INGESTION_JOB_CLAIM_TRANSITIONS,
    INGESTION_JOB_TRANSITIONS,
    IngestionJobStatus,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_ingestion_claim_access,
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

    def validate_claim(
        self,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """
        Validate a running ingestion claim before Stage 1 processing.

        This is an early authorization check, not a commit authorization.
        complete_stage1() must revalidate the claim and admission state
        inside its own transaction.
        """
        checked_at = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT *
                FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()

            if job is None:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            job_data = dict(job)

            if job_data["status"] != IngestionJobStatus.RUNNING.value:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            blocked_status = check_ingestion_claim_access(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                now=checked_at,
            )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            gate = check_user_document_gate(db, owner_id)

            if gate is None:
                blocked_status = check_document_write_access(
                    db=db,
                    document_id=job_data["document_id"],
                    owner_id=owner_id,
                    now=checked_at,
                )
            else:
                blocked_status = check_admitted_job_access(
                    db=db,
                    owner_id=owner_id,
                    document_id=job_data["document_id"],
                    job_id=job_id,
                    allowed_statuses=(
                        IngestionJobStatus.RUNNING.value,
                    ),
                )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            return RepositoryResult(
                status=DocumentWriteStatus.VALIDATED,
                data=job_data,
            )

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

    def claim_next_job(
        self,
        owner_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """
        Atomically claim the next eligible queued ingestion job.

        Claim identity consists of:
        - monotonically increasing claim_generation
        - a fresh UUID claim_id for each successful claim

        This method only claims queued jobs.
        Expired running-job recovery is handled by reclaim_expired_jobs().
        """
        claimed_at = resolve_now(now)

        settings = get_settings()
        lease_expires_at = (
            datetime.fromisoformat(claimed_at)
            + timedelta(seconds=settings.ingestion_lease_seconds)
        ).isoformat()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            candidates = db.execute(
                """
                SELECT
                    id,
                    document_id,
                    admitted_operation_id
                FROM ingestion_jobs
                WHERE owner_id = ?
                  AND status = ?
                ORDER BY created_at ASC, id ASC
                """,
                (
                    owner_id,
                    IngestionJobStatus.QUEUED.value,
                ),
            ).fetchall()

            # Empty queue takes precedence over gate status.
            if not candidates:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            gate = check_user_document_gate(db, owner_id)

            if gate is not None and gate["state"] == "fenced":
                return RepositoryResult(
                    status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                )

            first_blocked_status = None

            for candidate in candidates:
                job_id = candidate["id"]
                document_id = candidate["document_id"]

                if gate is not None:
                    # During draining, only jobs admitted before the gate
                    # closed may proceed.
                    if (
                        candidate["admitted_operation_id"]
                        != gate["operation_id"]
                    ):
                        if first_blocked_status is None:
                            first_blocked_status = (
                                DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                            )
                        continue

                else:
                    blocked_status = check_document_write_access(
                        db=db,
                        document_id=document_id,
                        owner_id=owner_id,
                        now=claimed_at,
                    )

                    if blocked_status is not None:
                        if first_blocked_status is None:
                            first_blocked_status = blocked_status
                        continue

                claim_id = str(uuid4())

                cursor = db.execute(
                    """
                    UPDATE ingestion_jobs
                    SET
                        status = ?,
                        attempt = attempt + 1,
                        error_message = NULL,
                        started_at = ?,
                        completed_at = NULL,
                        claim_generation = claim_generation + 1,
                        claim_id = ?,
                        lease_expires_at = ?,
                        updated_at = ?
                    WHERE id = ?
                      AND owner_id = ?
                      AND document_id = ?
                      AND status = ?
                    """,
                    (
                        IngestionJobStatus.RUNNING.value,
                        claimed_at,
                        claim_id,
                        lease_expires_at,
                        claimed_at,
                        job_id,
                        owner_id,
                        document_id,
                        IngestionJobStatus.QUEUED.value,
                    ),
                )

                if cursor.rowcount != 1:
                    continue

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

            return RepositoryResult(
                status=(
                    first_blocked_status
                    or DocumentWriteStatus.JOB_NOT_FOUND
                )
            )

    def heartbeat(
        self,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        checked_at = resolve_now(now)
        settings = get_settings()

        new_expiration = (
            datetime.fromisoformat(checked_at)
            + timedelta(seconds=settings.ingestion_lease_seconds)
        ).isoformat()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT status, document_id
                FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()

            if job is None:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            if job["status"] != IngestionJobStatus.RUNNING.value:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            # Check 1: claim identity and strict lease expiration.
            blocked_status = check_ingestion_claim_access(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                now=checked_at,
            )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            # Check 2: owner-level deletion admission gate.
            # No gate -> allowed.
            # Draining -> only the admitted job may continue.
            # Fenced -> heartbeat is rejected.
            blocked_status = check_admitted_job_access(
                db=db,
                owner_id=owner_id,
                document_id=job["document_id"],
                job_id=job_id,
                allowed_statuses=(IngestionJobStatus.RUNNING.value,),
            )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            cursor = db.execute(
                """
                UPDATE ingestion_jobs
                SET lease_expires_at = ?,
                    updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND status = 'running'
                  AND claim_generation = ?
                  AND claim_id = ?
                  AND lease_expires_at > ?
                """,
                (
                    new_expiration,
                    checked_at,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    checked_at,
                ),
            )

            if cursor.rowcount != 1:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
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

    def reclaim_expired_jobs(
        self,
        owner_id: str,
        now: str | None = None,
    ) -> RepositoryResult[builtins.list[dict[str, Any]]]:
        """
        Reclaim expired running jobs for one owner.

        If attempt < max_attempts:
            running -> queued

        If attempt >= max_attempts:
            running -> failed

        Reclaim does not increment attempt or claim_generation.
        The next successful claim increments both attempt and generation.
        """
        checked_at = resolve_now(now)
        max_attempts = get_settings().ingestion_max_attempts

        reclaimed: list[dict[str, Any]] = []

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            gate = check_user_document_gate(db, owner_id)

            # A fenced owner must not have jobs reclaimed or reactivated.
            if gate is not None and gate["state"] == "fenced":
                return RepositoryResult(
                    status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                )

            candidates = db.execute(
                """
                SELECT *
                FROM ingestion_jobs
                WHERE owner_id = ?
                  AND status = 'running'
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= ?
                ORDER BY lease_expires_at ASC, id ASC
                """,
                (owner_id, checked_at),
            ).fetchall()

            for candidate in candidates:
                job = dict(candidate)

                # During draining, only jobs from the admission snapshot
                # may be reclaimed.
                if (
                    gate is not None
                    and job["admitted_operation_id"] != gate["operation_id"]
                ):
                    continue

                exhausted = int(job["attempt"]) >= max_attempts

                if exhausted:
                    cursor = db.execute(
                        """
                        UPDATE ingestion_jobs
                        SET status = 'failed',
                            error_message = ?,
                            completed_at = ?,
                            claim_id = NULL,
                            lease_expires_at = NULL,
                            updated_at = ?
                        WHERE id = ?
                          AND owner_id = ?
                          AND status = 'running'
                          AND claim_generation = ?
                          AND claim_id = ?
                          AND lease_expires_at <= ?
                        """,
                        (
                            (
                                "Maximum ingestion attempts "
                                f"({max_attempts}) exceeded."
                            ),
                            checked_at,
                            checked_at,
                            job["id"],
                            owner_id,
                            job["claim_generation"],
                            job["claim_id"],
                            checked_at,
                        ),
                    )
                else:
                    cursor = db.execute(
                        """
                        UPDATE ingestion_jobs
                        SET status = 'queued',
                            error_message = NULL,
                            started_at = NULL,
                            completed_at = NULL,
                            claim_id = NULL,
                            lease_expires_at = NULL,
                            updated_at = ?
                        WHERE id = ?
                          AND owner_id = ?
                          AND status = 'running'
                          AND claim_generation = ?
                          AND claim_id = ?
                          AND lease_expires_at <= ?
                        """,
                        (
                            checked_at,
                            job["id"],
                            owner_id,
                            job["claim_generation"],
                            job["claim_id"],
                            checked_at,
                        ),
                    )

                if cursor.rowcount != 1:
                    continue

                updated = db.execute(
                    """
                    SELECT *
                    FROM ingestion_jobs
                    WHERE id = ? AND owner_id = ?
                    """,
                    (job["id"], owner_id),
                ).fetchone()

                if updated is not None:
                    reclaimed.append(dict(updated))

            # If an exhausted job was the final admitted job,
            # fence the gate in this same transaction.
            if gate is not None and gate["state"] == "draining":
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
                        SET state = 'fenced',
                            updated_at = ?
                        WHERE owner_id = ?
                          AND operation_id = ?
                          AND state = 'draining'
                        """,
                        (
                            checked_at,
                            owner_id,
                            gate["operation_id"],
                        ),
                    )

            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=reclaimed,
            )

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
        claim_generation: int | None = None,
        claim_id: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        target_status = status.lower()
        current_status = expected_status.lower()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT
                    id,
                    admitted_operation_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at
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

            # A claimed running job can only be completed by its
            # current owner while its lease is strictly unexpired.
            if (
                current_status == IngestionJobStatus.RUNNING.value
                and job["claim_id"] is not None
            ):
                if claim_generation is None or claim_id is None:
                    return RepositoryResult(
                        status=DocumentWriteStatus.INVALID_TRANSITION
                    )

                checked_at = resolve_now(now)

                blocked_status = check_ingestion_claim_access(
                    db=db,
                    job_id=job_id,
                    owner_id=owner_id,
                    claim_generation=claim_generation,
                    claim_id=claim_id,
                    now=checked_at,
                )

                if blocked_status is not None:
                    return RepositoryResult(status=blocked_status)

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
                """
                DELETE FROM ingestion_jobs
                WHERE document_id = ? AND owner_id = ?
                """,
                (document_id, owner_id),
            )

            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=cursor.rowcount,
            )
