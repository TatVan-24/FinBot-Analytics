from typing import Any

from core.database import get_db

from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryResult,
    check_admitted_job_access,
    check_document_write_access,
    check_user_document_gate,
    resolve_now,
)


class DatasetRepository:
    """Database operations for structured datasets."""

    def create(
        self,
        dataset: dict[str, Any],
        now: str | None = None,
        job_id: str | None = None,
    ) -> RepositoryResult[dict[str, Any]]:
        params = {
            **dataset,
            "source_filename": dataset.get("source_filename"),
            "source_sha256": dataset.get("source_sha256"),
            "source_purged_at": dataset.get("source_purged_at"),
        }

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            gate = check_user_document_gate(db, dataset["owner_id"])

            if gate is not None:
                if job_id is None:
                    return RepositoryResult(
                        status=DocumentWriteStatus.USER_DOCUMENTS_LOCKED
                    )

                blocked_status = check_admitted_job_access(
                    db=db,
                    owner_id=dataset["owner_id"],
                    document_id=dataset["document_id"],
                    job_id=job_id,
                    allowed_statuses=("running",),
                )
            else:
                blocked_status = check_document_write_access(
                    db=db,
                    document_id=dataset["document_id"],
                    owner_id=dataset["owner_id"],
                    now=resolve_now(now),
                )

            if blocked_status is not None:
                return RepositoryResult(status=blocked_status)

            db.execute(
                """
                INSERT INTO datasets (
                    id,
                    owner_id,
                    document_id,
                    name,
                    source_type,
                    schema_json,
                    row_count,
                    metadata_json,
                    data_storage_key,
                    created_at,
                    updated_at,
                    source_filename,
                    source_sha256,
                    source_purged_at
                )
                VALUES (
                    :id,
                    :owner_id,
                    :document_id,
                    :name,
                    :source_type,
                    :schema_json,
                    :row_count,
                    :metadata_json,
                    :data_storage_key,
                    :created_at,
                    :updated_at,
                    :source_filename,
                    :source_sha256,
                    :source_purged_at
                )
                """,
                params,
            )

            row = db.execute(
                """
                SELECT *
                FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset["id"], dataset["owner_id"]),
            ).fetchone()

            return RepositoryResult(
                status=DocumentWriteStatus.CREATED,
                data=dict(row),
            )

    def get_by_id(
        self,
        dataset_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT *
                FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        document_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT *
            FROM datasets
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if document_id:
            query += " AND document_id = ?"
            params.append(document_id)

        query += " ORDER BY created_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def delete(
        self,
        dataset_id: str,
        owner_id: str,
    ) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM datasets
                WHERE id = ? AND owner_id = ?
                """,
                (dataset_id, owner_id),
            )

            return cursor.rowcount > 0