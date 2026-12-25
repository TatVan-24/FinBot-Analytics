
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from core.database import get_db
from core.exceptions import InvariantViolationError 


class RagNamespaceRepository:
    """Backend-owned logical lifecycle and active-generation pointer."""

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _row_to_dict(row) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def get_building_generation(
        self,
        namespace: str = "default",
    ) -> dict[str, Any] | None:
        """Get the generation currently being built (status = 'building').

        Invariant: At most one generation may have the 'building' status at any time.
        If two or more are found, raise InvariantViolationError rather than silently
        selecting one, as this could mask a data integrity issue.
        """
        with get_db() as db:
            rows = db.execute(
                """
                SELECT g.*
                FROM rag_namespaces n
                JOIN rag_index_generations g
                  ON g.namespace_id = n.id
                WHERE n.name = ?
                  AND g.status = 'building'
                ORDER BY g.created_at DESC
                LIMIT 2
                """,
                (namespace,),  # <-- Truyền biến động, không hardcode
            ).fetchall()

            if len(rows) == 0:
                return None
            elif len(rows) == 1:
                return self._row_to_dict(rows[0])
            else:
                # len(rows) >= 2
                raise InvariantViolationError(
                    message=f"Invariant violation: Multiple building generations found for namespace '{namespace}'. Expected at most 1.",
                    details={
                        "namespace": namespace,
                        "found_count": len(rows),
                        "generation_ids": [row["id"] for row in rows]
                    }
                )

    def ensure_default_namespace(self) -> dict[str, Any]:
        now = self._now()

        with get_db() as db:
            db.execute(
                """
                INSERT OR IGNORE INTO rag_namespaces (
                    id, name, active_generation_id, created_at, updated_at
                )
                VALUES ('default', 'default', NULL, ?, ?)
                """,
                (now, now),
            )
            row = db.execute(
                "SELECT * FROM rag_namespaces WHERE name = 'default'"
            ).fetchone()

        return self._row_to_dict(row)

    def create_generation(
        self,
        generation_id: str,
        *,
        namespace: str = "default",
        compatibility: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

        now = self._now()
        compatibility_json = (
            json.dumps(compatibility, sort_keys=True)
            if compatibility is not None
            else None
        )

        with get_db() as db:
            namespace_row = db.execute(
                "SELECT id FROM rag_namespaces WHERE name = ?",
                (namespace,),
            ).fetchone()

            if namespace_row is None:
                raise ValueError(f"Unknown RAG namespace: {namespace}")

            existing = db.execute(
                """
                SELECT * FROM rag_index_generations
                WHERE id = ? AND namespace_id = ?
                """,
                (generation_id, namespace_row["id"]),
            ).fetchone()

            if existing is not None:
                existing_record = self._row_to_dict(existing)
                existing_compat = (
                    json.loads(existing_record["compatibility_json"])
                    if existing_record["compatibility_json"]
                    else None
                )
                if existing_compat != compatibility:
                    raise InvariantViolationError(
                        message=(
                            f"Generation '{generation_id}' already exists "
                            "with a different compatibility descriptor."
                        ),
                        details={
                            "generation_id": generation_id,
                            "existing_compatibility": existing_compat,
                            "requested_compatibility": compatibility,
                        },
                    )
                return existing_record

            db.execute(
                """
                INSERT INTO rag_index_generations (
                    id, namespace_id, status, compatibility_json,
                    created_at, updated_at, activated_at, retired_at
                )
                VALUES (?, ?, 'building', ?, ?, ?, NULL, NULL)
                """,
                (
                    generation_id,
                    namespace_row["id"],
                    compatibility_json,
                    now,
                    now,
                ),
            )

            row = db.execute(
                "SELECT * FROM rag_index_generations WHERE id = ?",
                (generation_id,),
            ).fetchone()

        return self._row_to_dict(row)

    def get_generation(
        self,
        generation_id: str,
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT * FROM rag_index_generations
                WHERE id = ?
                """,
                (generation_id,),
            ).fetchone()

        return self._row_to_dict(row)

    def get_active_generation(
        self,
        namespace: str = "default",
    ) -> dict[str, Any] | None:
        with get_db() as db:
            row = db.execute(
                """
                SELECT g.*
                FROM rag_namespaces n
                JOIN rag_index_generations g
                  ON g.id = n.active_generation_id
                 AND g.namespace_id = n.id
                WHERE n.name = ?
                  AND g.status = 'active'
                """,
                (namespace,),
            ).fetchone()

        return self._row_to_dict(row)

    def mark_generation_validating(
        self,
        generation_id: str,
    ) -> dict[str, Any]:
        return self._transition(
            generation_id,
            expected_status="building",
            new_status="validating",
        )

    def mark_generation_ready(
        self,
        generation_id: str,
    ) -> dict[str, Any]:
        return self._transition(
            generation_id,
            expected_statuses=("building", "validating"),
            new_status="ready",
        )

    def fail_generation(
        self,
        generation_id: str,
    ) -> dict[str, Any]:
        generation = self.get_generation(generation_id)
        if generation is None:
            raise ValueError(f"Generation not found: {generation_id}")

        if generation["status"] in ("active", "retired"):
            raise ValueError(
                f"Cannot fail generation in status {generation['status']}"
            )

        return self._transition(
            generation_id,
            expected_statuses=("building", "validating", "ready"),
            new_status="failed",
        )

    def _transition(
        self,
        generation_id: str,
        *,
        expected_status: str | None = None,
        expected_statuses: tuple[str, ...] | None = None,
        new_status: str,
    ) -> dict[str, Any]:
        allowed = (
            expected_statuses
            if expected_statuses is not None
            else (expected_status,)
        )

        placeholders = ", ".join("?" for _ in allowed)
        now = self._now()

        with get_db() as db:
            cursor = db.execute(
                f"""
                UPDATE rag_index_generations
                SET status = ?, updated_at = ?
                WHERE id = ?
                  AND status IN ({placeholders})
                """,
                (new_status, now, generation_id, *allowed),
            )

            if cursor.rowcount != 1:
                row = db.execute(
                    "SELECT status FROM rag_index_generations WHERE id = ?",
                    (generation_id,),
                ).fetchone()

                if row is None:
                    raise ValueError(f"Generation not found: {generation_id}")

                raise ValueError(
                    f"Invalid generation transition: "
                    f"{row['status']} -> {new_status}"
                )

            row = db.execute(
                "SELECT * FROM rag_index_generations WHERE id = ?",
                (generation_id,),
            ).fetchone()

        return self._row_to_dict(row)

    def activate_generation(
        self,
        generation_id: str,
        *,
        namespace: str = "default",
    ) -> dict[str, Any]:
        """Atomically retire the previous active generation and activate ready one."""
        now = self._now()

        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")

            namespace_row = db.execute(
                "SELECT id, active_generation_id FROM rag_namespaces WHERE name = ?",
                (namespace,),
            ).fetchone()

            if namespace_row is None:
                raise ValueError(f"Unknown RAG namespace: {namespace}")

            target = db.execute(
                """
                SELECT * FROM rag_index_generations
                WHERE id = ? AND namespace_id = ?
                """,
                (generation_id, namespace_row["id"]),
            ).fetchone()

            if target is None:
                raise ValueError(f"Generation not found: {generation_id}")

            if target["status"] != "ready":
                raise ValueError(
                    f"Only ready generations can be activated; "
                    f"got {target['status']}"
                )

            old_generation_id = namespace_row["active_generation_id"]

            if old_generation_id is not None:
                db.execute(
                    """
                    UPDATE rag_index_generations
                    SET status = 'retired',
                        retired_at = ?,
                        updated_at = ?
                    WHERE id = ?
                      AND namespace_id = ?
                      AND status = 'active'
                    """,
                    (now, now, old_generation_id, namespace_row["id"]),
                )

            db.execute(
                """
                UPDATE rag_index_generations
                SET status = 'active',
                    activated_at = ?,
                    updated_at = ?
                WHERE id = ?
                  AND namespace_id = ?
                  AND status = 'ready'
                """,
                (now, now, generation_id, namespace_row["id"]),
            )

            db.execute(
                """
                UPDATE rag_namespaces
                SET active_generation_id = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (generation_id, now, namespace_row["id"]),
            )

            row = db.execute(
                """
                SELECT * FROM rag_index_generations
                WHERE id = ?
                """,
                (generation_id,),
            ).fetchone()

        return self._row_to_dict(row)
