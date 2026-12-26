import sqlite3
from dataclasses import dataclass
from typing import Any, Sequence

from core.database import get_db
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_user_document_gate,
    resolve_now,
)
from dataclasses import dataclass, field

@dataclass(frozen=True)
class ChunkLookupResult:
    chunks: list[dict[str, Any]]
    missing_ids: list[str]
    ownership_mismatch_ids: list[str]
    document_relationship_mismatch_ids: list[str]
    scope_mismatch_ids: list[str] = field(default_factory=list)


class ChunkRepository:
    """Database operations for document chunks."""


    def create_many(
        self,
        chunks: list[dict[str, Any]],
        now: str | None = None,
        job_id: str | None = None,
    ) -> RepositoryResult[list[dict[str, Any]]]:
        if not chunks:
            return RepositoryResult(
                status=DocumentWriteStatus.CREATED,
                data=[],
            )

        identities = {
            (chunk["document_id"], chunk["owner_id"])
            for chunk in chunks
        }

        if len(identities) != 1:
            return RepositoryResult(
                status=DocumentWriteStatus.INVALID_INPUT
            )

        document_id, owner_id = next(iter(identities))

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            gate = check_user_document_gate(db, owner_id)

            if gate is not None:
                if job_id is None:
                    return RepositoryResult(
                        status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                    )

                blocked_status = check_admitted_job_access(
                    db=db,
                    owner_id=owner_id,
                    document_id=document_id,
                    job_id=job_id,
                    allowed_statuses=("running",),
                )
            else:
                blocked_status = check_document_write_access(
                    db=db,
                    document_id=document_id,
                    owner_id=owner_id,
                    now=resolve_now(now),
                )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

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
                chunks,
            )

            rows = db.execute(
                """
                SELECT *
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

    def get_by_document(
        self,
        document_id: str,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT * FROM chunks
                WHERE document_id = ? AND owner_id = ?
                ORDER BY chunk_index ASC
                """,
                (document_id, owner_id),
            ).fetchall()

            return [dict(row) for row in rows]

    def delete_by_document(
        self,
        document_id: str,
        owner_id: str,
        operation_id: str,
    ) -> RepositoryResult[int]:
        """Delete chunks only under the active, fenced deletion operation."""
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
                DELETE FROM chunks
                WHERE document_id = ? AND owner_id = ?
                """,
                (document_id, owner_id),
            )
            return RepositoryResult(
                status=DocumentWriteStatus.UPDATED,
                data=cursor.rowcount,
            )

    def lookup_by_ids(
        self,
        chunk_ids: Sequence[str],
        owner_id: str,
        allowed_document_ids: Sequence[str] | None = None,
    ) -> ChunkLookupResult:
        """Hydrate owner-authorized chunks within an optional document scope."""

        ordered_ids = list(dict.fromkeys(chunk_ids))

        if not ordered_ids:
            return ChunkLookupResult(
                chunks=[],
                missing_ids=[],
                ownership_mismatch_ids=[],
                document_relationship_mismatch_ids=[],
            )

        allowed_set = (
            set(allowed_document_ids)
            if allowed_document_ids is not None
            else None
        )

        if allowed_set == set():
            return ChunkLookupResult(
                chunks=[],
                missing_ids=[],
                ownership_mismatch_ids=[],
                document_relationship_mismatch_ids=[],
                scope_mismatch_ids=[],
            )

        chunks_by_id: dict[str, dict[str, Any]] = {}
        ownership_mismatch_ids: list[str] = []
        document_relationship_mismatch_ids: list[str] = []
        scope_mismatch_ids: list[str] = []
        missing_ids: list[str] = []

        batch_size = 900

        with get_db() as db:
            for start in range(0, len(ordered_ids), batch_size):
                batch = ordered_ids[start:start + batch_size]
                placeholders = ",".join("?" for _ in batch)

                # First retrieve identity and relationship information.
                # Do not load chunk content for out-of-scope chunks.
                rows = db.execute(
                    f"""
                    SELECT
                        c.id,
                        c.owner_id,
                        c.document_id,
                        d.id AS matched_document_id,
                        d.owner_id AS document_owner_id
                    FROM chunks AS c
                    LEFT JOIN documents AS d
                        ON d.id = c.document_id
                        AND d.owner_id = c.owner_id
                    WHERE c.id IN ({placeholders})
                    """,
                    batch,
                ).fetchall()

                identities = {
                    row["id"]: row
                    for row in rows
                }

                for chunk_id in batch:
                    row = identities.get(chunk_id)

                    if row is None:
                        missing_ids.append(chunk_id)
                        continue

                    if row["owner_id"] != owner_id:
                        ownership_mismatch_ids.append(chunk_id)
                        continue

                    if (
                        row["matched_document_id"] is None
                        or row["document_owner_id"] != owner_id
                    ):
                        document_relationship_mismatch_ids.append(
                            chunk_id
                        )
                        continue

                    if (
                        allowed_set is not None
                        and row["document_id"] not in allowed_set
                    ):
                        scope_mismatch_ids.append(chunk_id)

                eligible_ids = [
                    chunk_id
                    for chunk_id in batch
                    if chunk_id in identities
                    and identities[chunk_id]["owner_id"] == owner_id
                    and identities[chunk_id]["matched_document_id"] is not None
                    and identities[chunk_id]["document_owner_id"] == owner_id
                    and (
                        allowed_set is None
                        or identities[chunk_id]["document_id"] in allowed_set
                    )
                ]

                if not eligible_ids:
                    continue

                eligible_placeholders = ",".join(
                    "?" for _ in eligible_ids
                )

                hydrated_rows = db.execute(
                    f"""
                    SELECT c.*
                    FROM chunks AS c
                    JOIN documents AS d
                        ON d.id = c.document_id
                        AND d.owner_id = c.owner_id
                    WHERE c.id IN ({eligible_placeholders})
                    AND c.owner_id = ?
                    """,
                    (*eligible_ids, owner_id),
                ).fetchall()

                for row in hydrated_rows:
                    chunks_by_id[row["id"]] = dict(row)

        return ChunkLookupResult(
            chunks=[
                chunks_by_id[chunk_id]
                for chunk_id in ordered_ids
                if chunk_id in chunks_by_id
            ],
            missing_ids=missing_ids,
            ownership_mismatch_ids=ownership_mismatch_ids,
            document_relationship_mismatch_ids=(
                document_relationship_mismatch_ids
            ),
            scope_mismatch_ids=scope_mismatch_ids,
        )

    def get_by_ids(
        self,
        chunk_ids: Sequence[str],
        owner_id: str,
    ) -> list[dict[str, Any]]:
        """Backward-compatible owner-scoped chunk lookup."""

        result = self.lookup_by_ids(chunk_ids, owner_id)
        return result.chunks
