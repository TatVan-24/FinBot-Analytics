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
    RepositoryReason,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_ingestion_claim_access,
    check_ingestion_claim_access_with_reason,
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
                    status=DocumentWriteStatus.INVALID_TRANSITION,
                    reason=RepositoryReason.INVALID_STATE,
                )

            blocked_status, blocked_reason = (
                check_ingestion_claim_access_with_reason(
                    db=db,
                    job_id=job_id,
                    owner_id=owner_id,
                    claim_generation=claim_generation,
                    claim_id=claim_id,
                    now=checked_at,
                )
            )

            if blocked_status is not None:
                return RepositoryResult(
                    status=blocked_status,
                    reason=blocked_reason,
                )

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
        owner_id: str | None = None,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """
        Atomically claim the next eligible queued ingestion job.

        owner_id=None means a shared multi-tenant worker queue.
        Tenant admission and document access are always checked against
        the owner_id stored on the candidate job.
        """
        claimed_at = resolve_now(now)

        settings = get_settings()
        lease_expires_at = (
            datetime.fromisoformat(claimed_at)
            + timedelta(seconds=settings.ingestion_lease_seconds)
        ).isoformat()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            query = """
                SELECT
                    jobs.id,
                    jobs.owner_id,
                    jobs.document_id,
                    jobs.admitted_operation_id,
                    jobs.batch_id,
                    jobs.generation_id,
                    documents.status AS document_status
                FROM ingestion_jobs AS jobs
                JOIN documents
                ON documents.id = jobs.document_id
                AND documents.owner_id = jobs.owner_id
                JOIN ingestion_batches AS batches
                ON batches.id = jobs.batch_id
                AND batches.generation_id = jobs.generation_id
                JOIN ingestion_batch_documents AS members
                ON members.job_id = jobs.id
                AND members.batch_id = jobs.batch_id
                AND members.document_id = jobs.document_id
                AND members.owner_id = jobs.owner_id
                WHERE jobs.status = ?
                AND jobs.batch_id IS NOT NULL
                AND jobs.generation_id IS NOT NULL
                AND batches.status IN ('queued', 'processing')
                AND members.status = 'pending'
            """
            params: list[Any] = [IngestionJobStatus.QUEUED.value]

            if owner_id is not None:
                query += " AND jobs.owner_id = ?"
                params.append(owner_id)

            query += " ORDER BY jobs.created_at ASC, jobs.id ASC"
            candidates = db.execute(query, params).fetchall()

            if not candidates:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            first_blocked_status = None

            for candidate in candidates:
                job_id = candidate["id"]
                candidate_owner_id = candidate["owner_id"]
                document_id = candidate["document_id"]

                if candidate["document_status"] not in ("uploaded", "processing"):
                    if first_blocked_status is None:
                        first_blocked_status = DocumentWriteStatus.INVALID_TRANSITION
                    continue

                # Evaluate the gate for this candidate's owner only.
                # Evaluate admission against this candidate's actual owner.
                gate = check_user_document_gate(db, candidate_owner_id)

                blocked_status = check_admitted_job_access(
                    db=db,
                    owner_id=candidate_owner_id,
                    document_id=document_id,
                    job_id=job_id,
                    allowed_statuses=(IngestionJobStatus.QUEUED.value,),
                )

                if blocked_status is not None:
                    if first_blocked_status is None:
                        first_blocked_status = blocked_status
                    continue

                # Without an owner-level gate, retain document-level lock checks.
                if gate is None:
                    blocked_status = check_document_write_access(
                        db=db,
                        document_id=document_id,
                        owner_id=candidate_owner_id,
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
                        candidate_owner_id,
                        document_id,
                        IngestionJobStatus.QUEUED.value,
                    ),
                )

                if cursor.rowcount != 1:
                    continue

                # First claim moves uploaded -> processing.
                # Retries remain processing.
                if candidate["document_status"] == "uploaded":
                    document_cursor = db.execute(
                        """
                        UPDATE documents
                        SET status = 'processing', updated_at = ?
                        WHERE id = ?
                        AND owner_id = ?
                        AND status = 'uploaded'
                        """,
                        (claimed_at, document_id, candidate_owner_id),
                    )

                    if document_cursor.rowcount != 1:
                        db.rollback()
                        return RepositoryResult(
                            status=DocumentWriteStatus.INVALID_TRANSITION
                        )

                row = db.execute(
                    """
                    SELECT *
                    FROM ingestion_jobs
                    WHERE id = ? AND owner_id = ?
                    """,
                    (job_id, candidate_owner_id),
                ).fetchone()
                db.execute(
                    """
                    INSERT INTO ingestion_authorization_outbox (
                        event_type,
                        job_id,
                        owner_id,
                        claim_generation,
                        claim_id,
                        lease_expires_at,
                        created_at
                    )
                    VALUES ('claim', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        candidate_owner_id,
                        row["claim_generation"],
                        row["claim_id"],
                        row["lease_expires_at"],
                        claimed_at,
                    ),
                )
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

    @staticmethod
    def _detach_from_batch(db, job_id: str, owner_id: str) -> None:
        db.execute(
            "DELETE FROM ingestion_batch_documents "
            "WHERE job_id = ? AND owner_id = ?",
            (job_id, owner_id),
        )

    def list_owners_with_expired_jobs(
        self, now: str | None = None
    ) -> builtins.list[str]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT DISTINCT owner_id FROM ingestion_jobs
                WHERE status = 'running'
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= ?
                """,
                (resolve_now(now),),
            ).fetchall()
        return [row["owner_id"] for row in rows]

    def _fence_draining_gate_if_complete(
        self,
        db,
        owner_id: str,
        updated_at: str,
    ) -> None:
        """Fence a draining owner gate once all admitted jobs are terminal."""
        gate = check_user_document_gate(db, owner_id)
        if gate is None or gate["state"] != "draining":
            return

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
                (updated_at, owner_id, gate["operation_id"]),
            )

    def _recovery_fail_job_in_transaction(
        self,
        db,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        max_attempts: int,
        checked_at: str,
    ) -> RepositoryResult[dict[str, Any]]:
        """Atomically fail an exhausted expired claim from Recovery."""
        row = db.execute(
            """
            SELECT
                jobs.id,
                jobs.status,
                jobs.attempt,
                jobs.claim_generation,
                jobs.claim_id,
                jobs.lease_expires_at,
                documents.status AS document_status
            FROM ingestion_jobs AS jobs
            JOIN documents
              ON documents.id = jobs.document_id
             AND documents.owner_id = jobs.owner_id
            WHERE jobs.id = ?
              AND jobs.owner_id = ?
              AND jobs.document_id = ?
            """,
            (job_id, owner_id, document_id),
        ).fetchone()

        if row is None:
            return RepositoryResult(
                status=DocumentWriteStatus.JOB_NOT_FOUND
            )

        if (
            row["status"] != IngestionJobStatus.RUNNING.value
            or int(row["attempt"]) < max_attempts
            or row["claim_generation"] != claim_generation
            or row["claim_id"] != claim_id
            or row["lease_expires_at"] is None
            or row["lease_expires_at"] > checked_at
            or row["document_status"] not in ("uploaded", "processing")
        ):
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_TRANSITION
            )

        blocked_status = check_admitted_job_access(
            db=db,
            owner_id=owner_id,
            document_id=document_id,
            job_id=job_id,
            allowed_statuses=(IngestionJobStatus.RUNNING.value,),
        )
        if blocked_status is not None:
            return RepositoryResult(status=blocked_status)

        error_message = (
            f"Maximum ingestion attempts ({max_attempts}) exceeded "
            "after the worker lease expired."
        )
        cursor = db.execute(
            """
            UPDATE ingestion_jobs
            SET status = 'failed',
                error_message = ?,
                error_code = 'MAX_ATTEMPTS_EXCEEDED',
                failed_stage = 'recovery',
                failed_at = ?,
                failed_by = 'recovery',
                completed_at = ?,
                claim_id = NULL,
                lease_expires_at = NULL,
                updated_at = ?
            WHERE id = ?
              AND owner_id = ?
              AND document_id = ?
              AND status = 'running'
              AND attempt >= ?
              AND claim_generation = ?
              AND claim_id = ?
              AND lease_expires_at IS NOT NULL
              AND lease_expires_at <= ?
            """,
            (
                error_message,
                checked_at,
                checked_at,
                checked_at,
                job_id,
                owner_id,
                document_id,
                max_attempts,
                claim_generation,
                claim_id,
                checked_at,
            ),
        )
        if cursor.rowcount != 1:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_TRANSITION
            )

        document_cursor = db.execute(
            """
            UPDATE documents
            SET status = 'failed', updated_at = ?
            WHERE id = ?
              AND owner_id = ?
              AND status IN ('uploaded', 'processing')
            """,
            (checked_at, document_id, owner_id),
        )
        if document_cursor.rowcount != 1:
            db.rollback()
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_TRANSITION
            )

        # ✅ REVOKE: Emit revoke event when recovery fails an exhausted job.
        # Uses the snapshot values captured before the UPDATE cleared them.
        db.execute(
            """
            INSERT INTO ingestion_authorization_outbox (
                event_type,
                job_id,
                owner_id,
                claim_generation,
                claim_id,
                lease_expires_at,
                created_at
            )
            VALUES ('revoke', ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                owner_id,
                claim_generation,
                claim_id,
                row["lease_expires_at"],
                checked_at,
            ),
        )

        self._detach_from_batch(db, job_id, owner_id)
        self._fence_draining_gate_if_complete(db, owner_id, checked_at)

        updated = db.execute(
            """
            SELECT *
            FROM ingestion_jobs
            WHERE id = ? AND owner_id = ?
            """,
            (job_id, owner_id),
        ).fetchone()
        return RepositoryResult(
            status=DocumentWriteStatus.UPDATED,
            data=dict(updated),
        )

    def recovery_fail_job(
        self,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """Fail a job only if its current expired claim exhausted retries."""
        checked_at = resolve_now(now)
        max_attempts = get_settings().ingestion_max_attempts

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            return self._recovery_fail_job_in_transaction(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                document_id=document_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                max_attempts=max_attempts,
                checked_at=checked_at,
            )

    def _load_valid_worker_claim(
        self,
        db,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        checked_at: str,
    ):
        """Validate job/document linkage, claim fencing, lease and admission."""
        job = db.execute(
            """
            SELECT
                id,
                document_id,
                status,
                claim_generation,
                claim_id,
                lease_expires_at,
                batch_id
            FROM ingestion_jobs
            WHERE id = ?
              AND owner_id = ?
              AND document_id = ?
            """,
            (job_id, owner_id, document_id),
        ).fetchone()

        if job is None:
            return None, DocumentWriteStatus.JOB_NOT_FOUND

        if job["status"] != IngestionJobStatus.RUNNING.value:
            return None, DocumentWriteStatus.INVALID_TRANSITION

        blocked_status = check_ingestion_claim_access(
            db=db,
            job_id=job_id,
            owner_id=owner_id,
            claim_generation=claim_generation,
            claim_id=claim_id,
            now=checked_at,
        )
        if blocked_status is not None:
            return None, blocked_status

        blocked_status = check_admitted_job_access(
            db=db,
            owner_id=owner_id,
            document_id=document_id,
            job_id=job_id,
            allowed_statuses=(IngestionJobStatus.RUNNING.value,),
        )
        if blocked_status is not None:
            return None, blocked_status

        document = db.execute(
            """
            SELECT status
            FROM documents
            WHERE id = ? AND owner_id = ?
            """,
            (document_id, owner_id),
        ).fetchone()

        if document is None:
            return None, DocumentWriteStatus.DOCUMENT_NOT_FOUND

        if document["status"] not in ("uploaded", "processing"):
            return None, DocumentWriteStatus.INVALID_TRANSITION

        return job, None

    def finalize_ingestion_claim(
        self,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """Atomically finalize a valid claim and mark its Document ready."""
        checked_at = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job, blocked_status = self._load_valid_worker_claim(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                document_id=document_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                checked_at=checked_at,
            )
            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            cursor = db.execute(
                """
                UPDATE ingestion_jobs
                SET status = 'succeeded',
                    error_message = NULL,
                    completed_at = ?,
                    claim_id = NULL,
                    lease_expires_at = NULL,
                    updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND document_id = ?
                  AND status = 'running'
                  AND claim_generation = ?
                  AND claim_id = ?
                  AND lease_expires_at > ?
                """,
                (
                    checked_at, checked_at, job_id, owner_id, document_id,
                    claim_generation, claim_id, checked_at,
                ),
            )
            if cursor.rowcount != 1:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            document_cursor = db.execute(
                """
                UPDATE documents
                SET status = 'ready', updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND status IN ('uploaded', 'processing')
                """,
                (checked_at, document_id, owner_id),
            )
            if document_cursor.rowcount != 1:
                db.rollback()
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )
            # Revoke the worker's RAG write authorization in the same transaction.
            db.execute(
                """
                INSERT INTO ingestion_authorization_outbox (
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at
                )
                VALUES ('revoke', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    owner_id,
                    job["claim_generation"],
                    job["claim_id"],
                    job["lease_expires_at"],
                    checked_at,
                ),
            )
            self._fence_draining_gate_if_complete(db, owner_id, checked_at)

            if job["batch_id"] is not None:
                membership_cursor = db.execute(
                    """
                    UPDATE ingestion_batch_documents
                    SET status = 'indexed', indexed_at = ?
                    WHERE batch_id = ?
                      AND job_id = ?
                      AND document_id = ?
                      AND owner_id = ?
                      AND status = 'pending'
                    """,
                    (
                        checked_at,
                        job["batch_id"],
                        job_id,
                        document_id,
                        owner_id,
                    ),
                )
                if membership_cursor.rowcount != 1:
                    db.rollback()
                    return RepositoryResult(
                        status=DocumentWriteStatus.INVALID_TRANSITION,
                        reason=RepositoryReason.INVALID_STATE,
                    )

            row = db.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=dict(row),
            )

    def fail_ingestion_claim(
        self,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        error_code: str,
        error_message: str,
        failed_stage: str,
        failed_by: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """Atomically fail a valid claim and mark its Document failed."""
        checked_at = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job, blocked_status = self._load_valid_worker_claim(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                document_id=document_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                checked_at=checked_at,
            )
            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            cursor = db.execute(
                """
                UPDATE ingestion_jobs
                SET status = 'failed',
                    error_message = ?,
                    error_code = ?,
                    failed_stage = ?,
                    failed_at = ?,
                    failed_by = ?,
                    completed_at = ?,
                    claim_id = NULL,
                    lease_expires_at = NULL,
                    updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND document_id = ?
                  AND status = 'running'
                  AND claim_generation = ?
                  AND claim_id = ?
                  AND lease_expires_at > ?
                """,
                (
                    error_message, error_code, failed_stage, checked_at,
                    failed_by, checked_at, checked_at, job_id, owner_id,
                    document_id, claim_generation, claim_id, checked_at,
                ),
            )
            if cursor.rowcount != 1:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            document_cursor = db.execute(
                """
                UPDATE documents
                SET status = 'failed', updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND status IN ('uploaded', 'processing')
                """,
                (checked_at, document_id, owner_id),
            )
            if document_cursor.rowcount != 1:
                db.rollback()
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )
            db.execute(
                """
                INSERT INTO ingestion_authorization_outbox (
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at
                )
                VALUES ('revoke', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    owner_id,
                    job["claim_generation"],
                    job["claim_id"],
                    job["lease_expires_at"],
                    checked_at,
                ),
            )            

            self._fence_draining_gate_if_complete(db, owner_id, checked_at)

            # A permanently failed document leaves its batch so that it cannot
            # hold the namespace. The job keeps the failure reason.
            if job["batch_id"] is not None:
                self._detach_from_batch(db, job_id, owner_id)

            row = db.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=dict(row),
            )

    def retry_ingestion_claim(
        self,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """Release a valid claim and requeue its Job without regressing Document."""
        checked_at = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job, blocked_status = self._load_valid_worker_claim(
                db=db,
                job_id=job_id,
                owner_id=owner_id,
                document_id=document_id,
                claim_generation=claim_generation,
                claim_id=claim_id,
                checked_at=checked_at,
            )
            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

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
                  AND document_id = ?
                  AND status = 'running'
                  AND claim_generation = ?
                  AND claim_id = ?
                  AND lease_expires_at > ?
                """,
                (
                    checked_at, job_id, owner_id, document_id,
                    claim_generation, claim_id, checked_at,
                ),
            )
            if cursor.rowcount != 1:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            # Keep Document processing across retry/requeue. This also repairs
            # legacy running jobs whose Document was still uploaded.
            document_cursor = db.execute(
                """
                UPDATE documents
                SET status = 'processing', updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND status IN ('uploaded', 'processing')
                """,
                (checked_at, document_id, owner_id),
            )
            if document_cursor.rowcount != 1:
                db.rollback()
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )
            # Revoke the released claim before the job is claimed again.
            db.execute(
                """
                INSERT INTO ingestion_authorization_outbox (
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at
                )
                VALUES ('revoke', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    owner_id,
                    job["claim_generation"],
                    job["claim_id"],
                    job["lease_expires_at"],
                    checked_at,
                ),
            )
            row = db.execute(
                "SELECT * FROM ingestion_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            ).fetchone()
            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=dict(row),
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
            db.execute(
                """
                INSERT INTO ingestion_authorization_outbox (
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at
                )
                VALUES ('renew', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    owner_id,
                    row["claim_generation"],
                    row["claim_id"],
                    row["lease_expires_at"],
                    checked_at,
                ),
            )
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
                SELECT
                    jobs.*,
                    documents.status AS document_status
                FROM ingestion_jobs AS jobs
                JOIN documents
                ON documents.id = jobs.document_id
                AND documents.owner_id = jobs.owner_id
                WHERE jobs.owner_id = ?
                AND jobs.status = 'running'
                AND jobs.lease_expires_at IS NOT NULL
                AND jobs.lease_expires_at <= ?
                ORDER BY jobs.lease_expires_at ASC, jobs.id ASC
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
                    result = self._recovery_fail_job_in_transaction(
                        db=db,
                        job_id=job["id"],
                        owner_id=owner_id,
                        document_id=job["document_id"],
                        claim_generation=job["claim_generation"],
                        claim_id=job["claim_id"],
                        max_attempts=max_attempts,
                        checked_at=checked_at,
                    )
                    if (
                        result.status != DocumentWriteStatus.UPDATED
                        or result.data is None
                    ):
                        continue

                    reclaimed.append(result.data)
                    continue
                else:
                    document_status = job["document_status"]

                    # Recovery only requeues jobs whose documents can
                    # legitimately remain in the processing lifecycle.
                    if document_status not in ("uploaded", "processing"):
                        continue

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

                    # ✅ REVOKE: Emit revoke event when recovery requeues a job.
                    # Uses the snapshot `job` captured before the UPDATE cleared
                    # claim_id and lease_expires_at.
                    db.execute(
                        """
                        INSERT INTO ingestion_authorization_outbox (
                            event_type,
                            job_id,
                            owner_id,
                            claim_generation,
                            claim_id,
                            lease_expires_at,
                            created_at
                        )
                        VALUES ('revoke', ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            job["id"],
                            owner_id,
                            job["claim_generation"],
                            job["claim_id"],
                            job["lease_expires_at"],
                            checked_at,
                        ),
                    )

                    if document_status == "uploaded":
                        document_cursor = db.execute(
                            """
                            UPDATE documents
                            SET status = 'processing',
                                updated_at = ?
                            WHERE id = ?
                            AND owner_id = ?
                            AND status = 'uploaded'
                            """,
                            (checked_at, job["document_id"], owner_id),
                        )

                        if document_cursor.rowcount != 1:
                            db.rollback()
                            return RepositoryResult(
                                status=DocumentWriteStatus.INVALID_TRANSITION
                            )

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

            # A claimed running job must use a dedicated lifecycle operation:
            # finalize_ingestion_claim(), fail_ingestion_claim(), or
            # retry_ingestion_claim(). Generic updates cannot bypass these
            # operations, even when the caller supplies valid claim identity.
            if (
                current_status == IngestionJobStatus.RUNNING.value
                and job["claim_id"] is not None
            ):
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )
            transition = (current_status, target_status)

            if transition not in INGESTION_JOB_TRANSITIONS:
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )


            # Validate admission before mutating job state or emitting events.
            gate = check_user_document_gate(db, owner_id)

            if gate is not None:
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

            # Emit revoke only after the transition is accepted and persisted.
            if (
                current_status == IngestionJobStatus.RUNNING.value
                and target_status not in {
                    IngestionJobStatus.RUNNING.value,
                    IngestionJobStatus.QUEUED.value,
                }
                and job["claim_id"] is not None
            ):
                db.execute(
                    """
                    INSERT INTO ingestion_authorization_outbox (
                        event_type,
                        job_id,
                        owner_id,
                        claim_generation,
                        claim_id,
                        lease_expires_at,
                        created_at
                    )
                    VALUES ('revoke', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job["id"],
                        owner_id,
                        job["claim_generation"],
                        job["claim_id"],
                        job["lease_expires_at"],
                        updated_at,
                    ),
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

            # Batch membership references jobs with ON DELETE RESTRICT.
            db.execute(
                "DELETE FROM ingestion_batch_documents "
                "WHERE document_id = ? AND owner_id = ?",
                (document_id, owner_id),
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