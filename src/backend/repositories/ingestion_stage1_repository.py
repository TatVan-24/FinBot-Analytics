from typing import Any

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryReason,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_ingestion_claim_access_with_reason,
    check_user_document_gate,
    resolve_now,
)


class IngestionStage1Repository:
    """Atomically persist Stage 1 chunks and the job checkpoint."""

    _CHUNK_FIELDS = (
        "id",
        "owner_id",
        "document_id",
        "chunk_index",
        "content",
        "metadata_json",
        "token_count",
        "created_at",
    )

    def complete_stage1(
        self,
        *,
        job_id: str,
        owner_id: str,
        document_id: str,
        claim_generation: int,
        claim_id: str,
        chunks: list[dict[str, Any]],
        now: str | None = None,
    ) -> RepositoryResult[list[dict[str, Any]]]:
        checked_at = resolve_now(now)

        if not isinstance(chunks, list) or not chunks:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        # Validate the persistence contract before opening the transaction.
        required = set(self._CHUNK_FIELDS)
        chunk_ids: set[str] = set()
        normalized: list[dict[str, Any]] = []

        for index, chunk in enumerate(chunks, start=1):
            if not isinstance(chunk, dict) or not required.issubset(chunk):
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_INPUT
                )

            if (
                chunk["owner_id"] != owner_id
                or chunk["document_id"] != document_id
                or chunk["chunk_index"] != index
                or not isinstance(chunk["id"], str)
                or not chunk["id"]
                or chunk["id"] in chunk_ids
                or not isinstance(chunk["content"], str)
                or not chunk["content"]
                or not isinstance(chunk["metadata_json"], str)
                or not isinstance(chunk["created_at"], str)
                or (
                    chunk["token_count"] is not None
                    and (
                        not isinstance(chunk["token_count"], int)
                        or isinstance(chunk["token_count"], bool)
                        or chunk["token_count"] < 0
                    )
                )
            ):
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_INPUT
                )

            chunk_ids.add(chunk["id"])
            normalized.append({
                field: chunk[field]
                for field in self._CHUNK_FIELDS
            })

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            job = db.execute(
                """
                SELECT id, document_id, status, stage1_completed_at
                FROM ingestion_jobs
                WHERE id = ? AND owner_id = ?
                """,
                (job_id, owner_id),
            ).fetchone()

            if job is None:
                return RepositoryResult(
                    status=DocumentWriteStatus.JOB_NOT_FOUND
                )

            if (
                job["document_id"] != document_id
                or job["status"] != "running"
            ):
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
                    document_id=document_id,
                    owner_id=owner_id,
                    now=checked_at,
                )
            else:
                blocked_status = check_admitted_job_access(
                    db=db,
                    owner_id=owner_id,
                    document_id=document_id,
                    job_id=job_id,
                    allowed_statuses=("running",),
                )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            if job["stage1_completed_at"] is not None:
                existing = db.execute(
                    """
                    SELECT id, owner_id, document_id, chunk_index,
                           content, metadata_json, token_count, created_at
                    FROM chunks
                    WHERE document_id = ? AND owner_id = ?
                    ORDER BY chunk_index ASC
                    """,
                    (document_id, owner_id),
                ).fetchall()

                existing_records = [dict(row) for row in existing]

                comparison_fields = (
                    "id",
                    "owner_id",
                    "document_id",
                    "chunk_index",
                    "content",
                    "metadata_json",
                    "token_count",
                )

                existing_matches = (
                    len(existing_records) == len(normalized)
                    and all(
                        all(
                            existing[field] == expected[field]
                            for field in comparison_fields
                        )
                        for existing, expected in zip(
                            existing_records,
                            normalized,
                        )
                    )
                )

                if not existing_matches:
                    return RepositoryResult(
                        status=DocumentWriteStatus.INVALID_TRANSITION,
                        reason=RepositoryReason.CHECKPOINT_CONFLICT,
                    )

                return RepositoryResult(
                    status=DocumentWriteStatus.ALREADY_COMPLETED,
                    data=existing_records,
                )

            # Plain INSERT is intentional: any conflict must rollback.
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
                normalized,
            )

            cursor = db.execute(
                """
                UPDATE ingestion_jobs
                SET stage1_completed_at = ?, updated_at = ?
                WHERE id = ?
                  AND owner_id = ?
                  AND status = 'running'
                  AND claim_generation = ?
                  AND claim_id = ?
                  AND lease_expires_at > ?
                  AND stage1_completed_at IS NULL
                """,
                (
                    checked_at,
                    checked_at,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    checked_at,
                ),
            )

            if cursor.rowcount != 1:
                db.rollback()
                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION,
                    reason=RepositoryReason.INVALID_STATE,
                )

            rows = db.execute(
                """
                SELECT id, owner_id, document_id, chunk_index,
                       content, metadata_json, token_count, created_at
                FROM chunks
                WHERE document_id = ? AND owner_id = ?
                ORDER BY chunk_index ASC
                """,
                (document_id, owner_id),
            ).fetchall()

            return RepositoryResult(
                status=DocumentWriteStatus.CREATED,
                data=[dict(row) for row in rows],
            )