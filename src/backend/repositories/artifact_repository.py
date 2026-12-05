from typing import Any

from core.database import get_db
from typing import Any, List

class ArtifactRepository:
    """Database operations for artifacts."""

    def create(self, artifact: dict[str, Any]) -> dict[str, Any]:
        with get_db() as db:
            db.execute(
                """
                INSERT INTO artifacts (
                    id, owner_id, title, category, type,
                    status, created_at, updated_at
                )
                VALUES (
                    :id, :owner_id, :title, :category, :type,
                    :status, :created_at, :updated_at
                )
                """,
                artifact,
            )

            row = db.execute(
                """
                SELECT * FROM artifacts
                WHERE id = ? AND owner_id = ?
                """,
                (artifact["id"], artifact["owner_id"]),
            ).fetchone()

            return dict(row)

    def get_by_id(
        self,
        artifact_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM artifacts
                WHERE id = ? AND owner_id = ?
                """,
                (artifact_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def list(
        self,
        owner_id: str,
        search: str | None = None,
        category: str | None = None,
        status: str | None = None,
        artifact_type: str | None = None,
    ) -> list[dict[str, Any]]:
        query = """
            SELECT * FROM artifacts
            WHERE owner_id = ?
        """
        params: list[Any] = [owner_id]

        if search:
            query += " AND (title LIKE ? OR id LIKE ?)"
            params.extend([f"%{search}%", f"%{search}%"])

        if category:
            query += " AND category = ?"
            params.append(category)

        if status:
            query += " AND status = ?"
            params.append(status.lower())

        if artifact_type:
            query += " AND type = ?"
            params.append(artifact_type.upper())

        query += " ORDER BY updated_at DESC"

        with get_db() as db:
            rows = db.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def list_categories(self, owner_id: str) -> List[str]:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT DISTINCT category
                FROM artifacts
                WHERE owner_id = ?
                  AND category IS NOT NULL
                  AND TRIM(category) != ''
                ORDER BY category COLLATE NOCASE
                """,
                (owner_id,),
            ).fetchall()

            return [row["category"] for row in rows]

    def update(
        self,
        artifact_id: str,
        owner_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed_fields = {
            "title",
            "category",
            "status",
            "updated_at",
        }
        fields = {
            key: value
            for key, value in updates.items()
            if key in allowed_fields
        }

        if not fields:
            return self.get_by_id(artifact_id, owner_id)

        assignments = ", ".join(f"{key} = :{key}" for key in fields)
        params = {
            **fields,
            "artifact_id": artifact_id,
            "owner_id": owner_id,
        }

        with get_db() as db:
            db.execute(
                f"""
                UPDATE artifacts
                SET {assignments}
                WHERE id = :artifact_id AND owner_id = :owner_id
                """,
                params,
            )

            row = db.execute(
                """
                SELECT * FROM artifacts
                WHERE id = ? AND owner_id = ?
                """,
                (artifact_id, owner_id),
            ).fetchone()

            return dict(row) if row else None

    def delete(self, artifact_id: str, owner_id: str) -> bool:
        with get_db() as db:
            cursor = db.execute(
                """
                DELETE FROM artifacts
                WHERE id = ? AND owner_id = ?
                """,
                (artifact_id, owner_id),
            )

            return cursor.rowcount > 0