import json
import sqlite3
from pathlib import Path
from typing import Any


class GenerationConflictError(RuntimeError):
    """Raised when a generation identity is reused with different data."""


class GenerationNotFoundError(LookupError):
    """Raised when a generation does not exist."""


class GenerationNotSealedError(RuntimeError):
    """Raised when retrieval targets a generation that is still OPEN."""


class GenerationRepository:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS index_generations (
                    generation_id TEXT PRIMARY KEY,
                    creation_operation_id TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL
                        CHECK (status IN ('OPEN', 'SEALED')),
                    compatibility_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _validate_identity(generation_id: str, operation_id: str) -> None:
        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")
        if not isinstance(operation_id, str) or not operation_id.strip():
            raise ValueError("creation_operation_id must not be empty")

    @staticmethod
    def _serialize_compatibility(compatibility: dict[str, Any]) -> str:
        if not isinstance(compatibility, dict) or not compatibility:
            raise ValueError("compatibility must be a non-empty dictionary")
        try:
            return json.dumps(
                compatibility,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("compatibility must be JSON-serializable") from exc

    @staticmethod
    def _to_record(row: sqlite3.Row | tuple | None) -> dict | None:
        if row is None:
            return None
        return {
            "generation_id": row[0],
            "creation_operation_id": row[1],
            "status": row[2],
            "compatibility": json.loads(row[3]),
            "created_at": row[4],
            "updated_at": row[5],
        }

    def create_generation(
        self,
        generation_id: str,
        creation_operation_id: str,
        compatibility: dict[str, Any],
    ) -> dict:
        self._validate_identity(generation_id, creation_operation_id)
        compatibility_json = self._serialize_compatibility(compatibility)

        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        connection = self._connect()

        try:
            connection.execute("BEGIN IMMEDIATE")

            by_operation = connection.execute(
                """
                SELECT generation_id, creation_operation_id, status,
                       compatibility_json, created_at, updated_at
                FROM index_generations
                WHERE creation_operation_id = ?
                """,
                (creation_operation_id,),
            ).fetchone()

            if by_operation is not None:
                if (
                    by_operation[0] != generation_id
                    or by_operation[3] != compatibility_json
                ):
                    raise GenerationConflictError(
                        "creation_operation_id already exists "
                        "with a different generation or compatibility descriptor"
                    )
                connection.commit()
                return self._to_record(by_operation)

            by_generation = connection.execute(
                """
                SELECT generation_id, creation_operation_id, status,
                       compatibility_json, created_at, updated_at
                FROM index_generations
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()

            if by_generation is not None:
                raise GenerationConflictError(
                    "generation_id already exists with a different creation operation"
                )

            connection.execute(
                """
                INSERT INTO index_generations (
                    generation_id, creation_operation_id, status,
                    compatibility_json, created_at, updated_at
                )
                VALUES (?, ?, 'OPEN', ?, ?, ?)
                """,
                (
                    generation_id,
                    creation_operation_id,
                    compatibility_json,
                    now,
                    now,
                ),
            )
            connection.commit()

            return self.get_generation(generation_id)

        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_generation(self, generation_id: str) -> dict | None:
        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT generation_id, creation_operation_id, status,
                       compatibility_json, created_at, updated_at
                FROM index_generations
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()
            return self._to_record(row)
        finally:
            connection.close()

    def seal_generation(self, generation_id: str) -> dict:
        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

        from datetime import datetime, timezone

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                """
                SELECT generation_id, creation_operation_id, status,
                       compatibility_json, created_at, updated_at
                FROM index_generations
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()

            if row is None:
                raise GenerationNotFoundError(
                    f"generation not found: {generation_id}"
                )

            if row[2] == "OPEN":
                connection.execute(
                    """
                    UPDATE index_generations
                    SET status = 'SEALED', updated_at = ?
                    WHERE generation_id = ? AND status = 'OPEN'
                    """,
                    (
                        datetime.now(timezone.utc).isoformat(),
                        generation_id,
                    ),
                )

            connection.commit()
            return self.get_generation(generation_id)

        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()