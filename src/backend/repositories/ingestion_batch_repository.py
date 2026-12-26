from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    IngestionJobStatus,
    RepositoryResult,
    resolve_now,
)


BATCH_STATUSES = {
    "provisioning",
    "queued",
    "processing",
    "finalizing",
    "completed",
    "failed",
}

ACTIVE_BATCH_STATUSES = (
    "provisioning",
    "queued",
    "processing",
    "finalizing",
    "failed",
)


@dataclass(frozen=True)
class BatchMemberJob:
    document_id: str
    job_id: str
    owner_id: str
    job_status: str
    job_attempt: int
    job_error_message: str | None
    membership_status: str
    indexed_at: str | None


class IngestionBatchRepository:
    """Database operations for ingestion batches and their membership."""

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_batch_atomic(
        self,
        *,
        owner_id: str,
        namespace_id: str,
        generation_id: str,
        compatibility: dict[str, Any],
        document_job_pairs: list[tuple[str, str]],
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        """Create a batch, snapshot membership, and bind jobs atomically.

        document_job_pairs is a list of (document_id, job_id) where job_id
        is the queued job previously created by upload for that document.
        """
        if not document_job_pairs:
            return RepositoryResult(DocumentWriteStatus.INVALID_INPUT)

        timestamp = resolve_now(now)
        batch_id = str(uuid4())

        import json as _json

        compatibility_json = _json.dumps(
            compatibility, sort_keys=True, separators=(",", ":")
        )

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            # Serialize: no other active batch may hold the namespace.
            conflicting = db.execute(
                """
                SELECT id, status FROM ingestion_batches
                WHERE namespace_id = ?
                AND status IN (
                    'provisioning',
                    'queued',
                    'processing',
                    'finalizing',
                    'failed'
                )
                """,
                (namespace_id,),
            ).fetchone()

            if conflicting is not None:
                return RepositoryResult(
                    DocumentWriteStatus.INVALID_TRANSITION
                )

            # Verify documents and jobs are eligible before inserting.
            for document_id, job_id in document_job_pairs:
                document = db.execute(
                    """
                    SELECT id, status FROM documents
                    WHERE id = ? AND owner_id = ?
                    """,
                    (document_id, owner_id),
                ).fetchone()

                if document is None:
                    return RepositoryResult(
                        DocumentWriteStatus.DOCUMENT_NOT_FOUND
                    )

                if document["status"] != "uploaded":
                    return RepositoryResult(
                        DocumentWriteStatus.INVALID_TRANSITION
                    )

                job = db.execute(
                    """
                    SELECT id, status, batch_id FROM ingestion_jobs
                    WHERE id = ? AND owner_id = ? AND document_id = ?
                    """,
                    (job_id, owner_id, document_id),
                ).fetchone()

                if job is None:
                    return RepositoryResult(
                        DocumentWriteStatus.JOB_NOT_FOUND
                    )

                if job["status"] != IngestionJobStatus.QUEUED.value:
                    return RepositoryResult(
                        DocumentWriteStatus.INVALID_TRANSITION
                    )

                if job["batch_id"] is not None:
                    return RepositoryResult(
                        DocumentWriteStatus.INVALID_TRANSITION
                    )

                already_member = db.execute(
                    """
                    SELECT 1 FROM ingestion_batch_documents
                    WHERE document_id = ?
                    """,
                    (document_id,),
                ).fetchone()

                if already_member is not None:
                    return RepositoryResult(
                        DocumentWriteStatus.INVALID_TRANSITION
                    )

            db.execute(
                """
                INSERT INTO ingestion_batches (
                    id,
                    owner_id,
                    namespace_id,
                    generation_id,
                    status,
                    compatibility_json,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, 'provisioning', ?, ?, ?)
                """,
                (
                    batch_id,
                    owner_id,
                    namespace_id,
                    generation_id,
                    compatibility_json,
                    timestamp,
                    timestamp,
                ),
            )

            for document_id, job_id in document_job_pairs:
                db.execute(
                    """
                    INSERT INTO ingestion_batch_documents (
                        batch_id,
                        document_id,
                        owner_id,
                        job_id,
                        status,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, 'pending', ?)
                    """,
                    (
                        batch_id,
                        document_id,
                        owner_id,
                        job_id,
                        timestamp,
                    ),
                )

                db.execute(
                    """
                    UPDATE ingestion_jobs
                    SET batch_id = ?, generation_id = ?, updated_at = ?
                    WHERE id = ? AND owner_id = ?
                    """,
                    (
                        batch_id,
                        generation_id,
                        timestamp,
                        job_id,
                        owner_id,
                    ),
                )

            row = db.execute(
                "SELECT * FROM ingestion_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()

            return RepositoryResult(
                DocumentWriteStatus.CREATED,
                data=dict(row),
            )

    def get_batch(
        self,
        batch_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM ingestion_batches
                WHERE id = ? AND owner_id = ?
                """,
                (batch_id, owner_id),
            ).fetchone()
            return dict(row) if row else None

    def get_batch_by_generation(
        self,
        generation_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM ingestion_batches
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_batches(
        self,
        owner_id: str,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM ingestion_batches WHERE owner_id = ?"
        params: list[Any] = [owner_id]
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def update_status(
        self,
        batch_id: str,
        owner_id: str,
        expected_status: str,
        new_status: str,
        *,
        completed_at: str | None = None,
        error_message: str | None = None,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        timestamp = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            cursor = db.execute(
                """
                UPDATE ingestion_batches
                SET status = ?,
                    updated_at = ?,
                    completed_at = COALESCE(?, completed_at),
                    error_message = ?
                WHERE id = ? AND owner_id = ? AND status = ?
                """,
                (
                    new_status,
                    timestamp,
                    completed_at,
                    error_message,
                    batch_id,
                    owner_id,
                    expected_status,
                ),
            )

            if cursor.rowcount != 1:
                return RepositoryResult(
                    DocumentWriteStatus.INVALID_TRANSITION
                )

            row = db.execute(
                "SELECT * FROM ingestion_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()
            return RepositoryResult(
                DocumentWriteStatus.UPDATED,
                data=dict(row),
            )

    def list_member_jobs(
        self,
        batch_id: str,
        owner_id: str,
    ) -> list[BatchMemberJob]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    d.document_id,
                    d.job_id,
                    d.owner_id,
                    j.status AS job_status,
                    j.attempt AS job_attempt,
                    j.error_message AS job_error_message,
                    d.status AS membership_status,
                    d.indexed_at
                FROM ingestion_batch_documents AS d
                JOIN ingestion_jobs AS j
                    ON j.id = d.job_id
                    AND j.owner_id = d.owner_id
                WHERE d.batch_id = ? AND d.owner_id = ?
                ORDER BY d.created_at ASC, d.document_id ASC
                """,
                (batch_id, owner_id),
            ).fetchall()

            return [
                BatchMemberJob(
                    document_id=row["document_id"],
                    job_id=row["job_id"],
                    owner_id=row["owner_id"],
                    job_status=row["job_status"],
                    job_attempt=row["job_attempt"],
                    job_error_message=row["job_error_message"],
                    membership_status=row["membership_status"],
                    indexed_at=row["indexed_at"],
                )
                for row in rows
            ]

    def list_unfinished_batches(self) -> list[dict[str, Any]]:
        with get_db() as db:
            # Self-heal batches that still hold an already-failed document.
            db.execute(
                """
                DELETE FROM ingestion_batch_documents
                WHERE job_id IN (
                    SELECT id FROM ingestion_jobs WHERE status = 'failed'
                )
                AND batch_id IN (
                    SELECT id FROM ingestion_batches
                    WHERE status IN ('queued', 'processing', 'finalizing')
                )
                """
            )
            rows = db.execute(
                """
                SELECT id, owner_id FROM ingestion_batches
                WHERE status IN ('queued', 'processing', 'finalizing')
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def list_failed_document_ids(
        self, batch_id: str, owner_id: str
    ) -> list[str]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT document_id FROM ingestion_jobs
                WHERE batch_id = ? AND owner_id = ? AND status = 'failed'
                """,
                (batch_id, owner_id),
            ).fetchall()
        return [row["document_id"] for row in rows]

    def delete_empty_batch(self, batch_id: str, owner_id: str) -> bool:
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """
                DELETE FROM ingestion_batches
                WHERE id = ? AND owner_id = ?
                AND status != 'completed'
                AND NOT EXISTS (
                    SELECT 1 FROM ingestion_batch_documents WHERE batch_id = ?
                )
                """,
                (batch_id, owner_id, batch_id),
            )
            return cursor.rowcount == 1

    def next_admissible_documents(
        self, namespace_id: str
    ) -> tuple[str, list[str]] | None:
        """Unbatched queued documents of the longest-waiting owner.

        An owner with a deletion gate may only batch jobs that the gate
        admitted while it is draining; otherwise the drain never finishes.
        """
        with get_db() as db:
            busy = db.execute(
                """
                SELECT 1 FROM ingestion_batches
                WHERE namespace_id = ?
                AND status IN (
                    'provisioning', 'queued', 'processing', 'finalizing', 'failed'
                )
                """,
                (namespace_id,),
            ).fetchone()
            if busy is not None:
                return None
            rows = db.execute(
                """
                SELECT jobs.owner_id, jobs.document_id
                FROM ingestion_jobs AS jobs
                JOIN documents
                ON documents.id = jobs.document_id
                AND documents.owner_id = jobs.owner_id
                LEFT JOIN user_document_gates AS gates
                ON gates.owner_id = jobs.owner_id
                WHERE jobs.status = 'queued'
                AND jobs.batch_id IS NULL
                AND documents.status = 'uploaded'
                AND (
                    gates.owner_id IS NULL
                    OR (
                        gates.state = 'draining'
                        AND jobs.admitted_operation_id = gates.operation_id
                    )
                )
                ORDER BY jobs.created_at ASC, jobs.id ASC
                """
            ).fetchall()
        if not rows:
            return None
        owner_id = rows[0]["owner_id"]
        return owner_id, [r["document_id"] for r in rows if r["owner_id"] == owner_id]

    def list_stale_provisioning(self, updated_before: str) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                "SELECT id, owner_id, generation_id FROM ingestion_batches "
                "WHERE status = 'provisioning' AND updated_at < ?",
                (updated_before,),
            ).fetchall()
        return [dict(row) for row in rows]

    def release_unstarted_batch(self, batch_id: str, owner_id: str) -> None:
        """Undo a batch whose provisioning failed; its jobs can be re-batched."""
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            batch = db.execute(
                "SELECT status FROM ingestion_batches "
                "WHERE id = ? AND owner_id = ?",
                (batch_id, owner_id),
            ).fetchone()
            if batch is None or batch["status"] != "provisioning":
                return
            db.execute(
                "UPDATE ingestion_jobs SET batch_id = NULL, generation_id = NULL "
                "WHERE batch_id = ? AND owner_id = ? AND status = 'queued'",
                (batch_id, owner_id),
            )
            db.execute(
                "DELETE FROM ingestion_batch_documents WHERE batch_id = ?",
                (batch_id,),
            )
            db.execute("DELETE FROM ingestion_batches WHERE id = ?", (batch_id,))

    def mark_membership_indexed(
        self,
        batch_id: str,
        document_id: str,
        owner_id: str,
        now: str | None = None,
    ) -> bool:
        timestamp = resolve_now(now)
        with get_db() as db:
            cursor = db.execute(
                """
                UPDATE ingestion_batch_documents
                SET status = 'indexed', indexed_at = ?
                WHERE batch_id = ? AND document_id = ? AND owner_id = ?
                AND status = 'pending'
                """,
                (timestamp, batch_id, document_id, owner_id),
            )
            return cursor.rowcount > 0

    def retry_batch_atomic(
        self,
        *,
        batch_id: str,
        owner_id: str,
        now: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        timestamp = resolve_now(now)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            batch = db.execute(
                "SELECT * FROM ingestion_batches WHERE id = ? AND owner_id = ?",
                (batch_id, owner_id),
            ).fetchone()

            if batch is None:
                return RepositoryResult(DocumentWriteStatus.JOB_NOT_FOUND)

            if batch["status"] != "failed":
                return RepositoryResult(DocumentWriteStatus.INVALID_TRANSITION)

            active_count = db.execute(
                """
                SELECT COUNT(*) AS c FROM ingestion_jobs
                WHERE batch_id = ? AND owner_id = ?
                AND status IN ('queued', 'running')
                """,
                (batch_id, owner_id),
            ).fetchone()["c"]

            if active_count > 0:
                return RepositoryResult(DocumentWriteStatus.INVALID_TRANSITION)

            failed_jobs = db.execute(
                """
                SELECT d.job_id, d.document_id
                FROM ingestion_batch_documents AS d
                JOIN ingestion_jobs AS j ON j.id = d.job_id
                WHERE d.batch_id = ? AND d.owner_id = ?
                AND j.status = 'failed'
                AND j.claim_id IS NULL
                AND j.lease_expires_at IS NULL
                """,
                (batch_id, owner_id),
            ).fetchall()

            if not failed_jobs:
                return RepositoryResult(DocumentWriteStatus.INVALID_TRANSITION)

            # requeued_ids: list[str] = []
            # for row in failed_jobs:
            #     cursor = db.execute(
            #         """
            #         UPDATE ingestion_jobs
            #         SET status = 'queued',
            #             error_message = NULL,
            #             started_at = NULL,
            #             completed_at = NULL,
            #             updated_at = ?
            #         WHERE id = ? AND owner_id = ? AND batch_id = ?
            #         AND status = 'failed'
            #         AND claim_id IS NULL
            #         AND lease_expires_at IS NULL
            #         """,
            #         (timestamp, row["job_id"], owner_id, batch_id),
            #     )
            #     if cursor.rowcount == 1:
            #         requeued_ids.append(row["job_id"])

            # if not requeued_ids:
            #     return RepositoryResult(DocumentWriteStatus.INVALID_TRANSITION)
            requeued_ids: list[str] = []

            for row in failed_jobs:
                cursor = db.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'queued',
                        error_message = NULL,
                        started_at = NULL,
                        completed_at = NULL,
                        updated_at = ?
                    WHERE id = ? AND owner_id = ? AND batch_id = ?
                    AND status = 'failed'
                    AND claim_id IS NULL
                    AND lease_expires_at IS NULL
                    """,
                    (timestamp, row["job_id"], owner_id, batch_id),
                )

                if cursor.rowcount != 1:
                    db.rollback()
                    return RepositoryResult(
                        DocumentWriteStatus.INVALID_TRANSITION
                    )

                requeued_ids.append(row["job_id"])

            if not requeued_ids:
                db.rollback()
                return RepositoryResult(
                    DocumentWriteStatus.INVALID_TRANSITION
                )

            placeholders = ",".join("?" for _ in requeued_ids)

            membership_cursor = db.execute(
                f"""
                UPDATE ingestion_batch_documents
                SET status = 'pending',
                    indexed_at = NULL
                WHERE batch_id = ?
                AND owner_id = ?
                AND job_id IN ({placeholders})
                AND status = 'pending'
                """,
                (batch_id, owner_id, *requeued_ids),
            )

            if membership_cursor.rowcount != len(requeued_ids):
                db.rollback()
                return RepositoryResult(
                    DocumentWriteStatus.INVALID_TRANSITION
                )

            batch_cursor = db.execute(
                """
                UPDATE ingestion_batches
                SET status = 'queued',
                    error_message = NULL,
                    updated_at = ?
                WHERE id = ?
                AND owner_id = ?
                AND status = 'failed'
                """,
                (timestamp, batch_id, owner_id),
            )

            if batch_cursor.rowcount != 1:
                db.rollback()
                return RepositoryResult(
                    DocumentWriteStatus.INVALID_TRANSITION
                )
            row = db.execute(
                "SELECT * FROM ingestion_batches WHERE id = ?",
                (batch_id,),
            ).fetchone()
            return RepositoryResult(
                DocumentWriteStatus.UPDATED,
                data={"batch": dict(row), "requeued_jobs": len(requeued_ids)},
            )