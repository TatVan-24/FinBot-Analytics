from typing import Any

from core.database import get_db


class ArtifactVersionRepository:
    """Database operations for immutable artifact versions."""

    def create(
        self,
        version: dict[str, Any],
    ) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO artifact_versions (
                    id,
                    artifact_id,
                    version_number,
                    task_id,
                    summary,
                    html,
                    created_at
                )
                VALUES (
                    :id,
                    :artifact_id,
                    :version_number,
                    :task_id,
                    :summary,
                    :html,
                    :created_at
                )
                """,
                version,
            )

            row = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE id = ?
                """,
                (version["id"],),
            ).fetchone()

            return dict(row)

    def create_next(
        self,
        artifact_id: str,
        task_id: str | None,
        summary: str | None,
        html: str,
        created_at: str,
        version_id: str,
    ) -> dict[str, Any]:
        """Atomically assign the next version number for an artifact."""
        with get_db() as db:
            db.execute(
                """
                INSERT INTO artifact_versions (
                    id,
                    artifact_id,
                    version_number,
                    task_id,
                    summary,
                    html,
                    created_at
                )
                SELECT
                    ?,
                    ?,
                    COALESCE(MAX(version_number), 0) + 1,
                    ?,
                    ?,
                    ?,
                    ?
                FROM artifact_versions
                WHERE artifact_id = ?
                """,
                (
                    version_id,
                    artifact_id,
                    task_id,
                    summary,
                    html,
                    created_at,
                    artifact_id,
                ),
            )

            row = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE id = ?
                """,
                (version_id,),
            ).fetchone()

            return dict(row)

    def get_by_id(self, version_id: str) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE id = ?
                """,
                (version_id,),
            ).fetchone()

            return dict(row) if row else None

    def get_by_number(
        self,
        artifact_id: str,
        version_number: int,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE artifact_id = ? AND version_number = ?
                """,
                (artifact_id, version_number),
            ).fetchone()

            return dict(row) if row else None

    def get_latest(self, artifact_id: str) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE artifact_id = ?
                ORDER BY version_number DESC
                LIMIT 1
                """,
                (artifact_id,),
            ).fetchone()

            return dict(row) if row else None

    def list_by_artifact(self, artifact_id: str) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE artifact_id = ?
                ORDER BY version_number DESC
                """,
                (artifact_id,),
            ).fetchall()

            return [dict(row) for row in rows]

    def list_by_task(self, task_id: str) -> list[dict[str, Any]]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT * FROM artifact_versions
                WHERE task_id = ?
                ORDER BY created_at DESC
                """,
                (task_id,),
            ).fetchall()

            return [dict(row) for row in rows]