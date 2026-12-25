
from typing import Any

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryResult,
    resolve_now,
)


class IngestionAuthorizationOutboxRepository:
    """Read and acknowledge committed ingestion authorization events."""

    def list_pending(
        self,
        limit: int = 100,
    ) -> RepositoryResult[list[dict[str, Any]]]:
        if limit < 1 or limit > 1000:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    sequence,
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at
                FROM ingestion_authorization_outbox
                WHERE delivered_at IS NULL
                ORDER BY sequence ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=[dict(row) for row in rows],
            )

    def list_after(
        self,
        sequence: int,
        limit: int = 1,
    ) -> RepositoryResult[list[dict[str, Any]]]:
        """Read retained events after a mirror cursor, including delivered events."""
        if sequence < 0 or limit < 1 or limit > 1000:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    sequence,
                    event_type,
                    job_id,
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    created_at,
                    delivered_at
                FROM ingestion_authorization_outbox
                WHERE sequence > ?
                ORDER BY sequence ASC
                LIMIT ?
                """,
                (sequence, limit),
            ).fetchall()

        return RepositoryResult(
            status=DocumentWriteStatus.UPDATED,
            data=[dict(row) for row in rows],
        )

    def acknowledge(
        self,
        sequence: int,
        delivered_at: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        if sequence < 1:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        checked_at = resolve_now(delivered_at)

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            cursor = db.execute(
                """
                UPDATE ingestion_authorization_outbox
                SET delivered_at = ?
                WHERE sequence = ?
                  AND delivered_at IS NULL
                """,
                (checked_at, sequence),
            )

            if cursor.rowcount != 1:
                row = db.execute(
                    """
                    SELECT *
                    FROM ingestion_authorization_outbox
                    WHERE sequence = ?
                    """,
                    (sequence,),
                ).fetchone()

                if row is None:
                    return RepositoryResult(
                        status=DocumentWriteStatus.JOB_NOT_FOUND
                    )

                # Already acknowledged: idempotent success.
                if row["delivered_at"] is not None:
                    return RepositoryResult(
                        status=DocumentWriteStatus.UPDATED,
                        data=dict(row),
                    )

                return RepositoryResult(
                    status=DocumentWriteStatus.INVALID_TRANSITION
                )

            row = db.execute(
                """
                SELECT *
                FROM ingestion_authorization_outbox
                WHERE sequence = ?
                """,
                (sequence,),
            ).fetchone()

            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=dict(row),
            )
