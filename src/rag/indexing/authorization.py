import json
import sqlite3
from pathlib import Path
from typing import Any


class AuthorizationEventError(RuntimeError):
    """Raised when an authorization event is stale, invalid, or out of order."""


class AuthorizationMirror:
    """RAG-owned mirror of Backend worker authorization.

    This repository only accesses the RAG index database.
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS authorization_mirror_state (
                    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                    last_sequence INTEGER NOT NULL
                );

                INSERT OR IGNORE INTO authorization_mirror_state (
                    singleton_id, last_sequence
                ) VALUES (1, 0);

                CREATE TABLE IF NOT EXISTS rag_authorizations (
                    job_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    claim_generation INTEGER NOT NULL,
                    claim_id TEXT NOT NULL,
                    lease_expires_at TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL,
                    revoked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS applied_authorization_events (
                    sequence INTEGER PRIMARY KEY,
                    payload_json TEXT NOT NULL
                );
            """)

            # Compatibility migration for existing index.db
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(rag_authorizations)"
                ).fetchall()
            }
            if "revoked_at" not in columns:
                connection.execute(
                    "ALTER TABLE rag_authorizations ADD COLUMN revoked_at TEXT"
                )

            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _validate_event(event: dict[str, Any]) -> None:
        required = (
            "sequence",
            "event_type",
            "job_id",
            "owner_id",
            "claim_generation",
            "claim_id",
            "lease_expires_at",
        )
        missing = [key for key in required if key not in event]
        if missing:
            raise ValueError(
                f"authorization event missing fields: {missing}"
            )

        if not isinstance(event["sequence"], int) or event["sequence"] < 1:
            raise ValueError("sequence must be a positive integer")

        if event["event_type"] not in {"claim", "renew", "revoke"}:
            raise ValueError("unsupported authorization event_type")
        if event["event_type"] == "revoke":
            if (
                not isinstance(event.get("created_at"), str)
                or not event["created_at"].strip()
            ):
                raise ValueError("revoke event requires created_at")

        for key in ("job_id", "owner_id", "claim_id", "lease_expires_at"):
            if not isinstance(event[key], str) or not event[key].strip():
                raise ValueError(f"{key} must not be empty")

        if (
            not isinstance(event["claim_generation"], int)
            or event["claim_generation"] < 1
        ):
            raise ValueError("claim_generation must be a positive integer")

    @staticmethod
    def _payload(event: dict[str, Any]) -> str:
        payload_data = {
            key: event[key]
            for key in (
                "sequence",
                "event_type",
                "job_id",
                "owner_id",
                "claim_generation",
                "claim_id",
                "lease_expires_at",
            )
        }
        if "created_at" in event:
            payload_data["created_at"] = event["created_at"]

        return json.dumps(
            payload_data,
            sort_keys=True,
            separators=(",", ":"),
        )

    def apply_event(self, event: dict[str, Any]) -> bool:
        """Apply one event atomically.

        Returns True when newly applied and False for an identical retry.
        Raises AuthorizationEventError for ordering or identity conflicts.
        """
        self._validate_event(event)

        sequence = event["sequence"]
        job_id = event["job_id"]
        generation = event["claim_generation"]
        claim_id = event["claim_id"]
        lease_expires_at = event["lease_expires_at"]
        payload = self._payload(event)

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")

            previous_event = connection.execute(
                """
                SELECT payload_json
                FROM applied_authorization_events
                WHERE sequence = ?
                """,
                (sequence,),
            ).fetchone()

            if previous_event is not None:
                if previous_event["payload_json"] != payload:
                    raise AuthorizationEventError(
                        f"sequence {sequence} was replayed with different data"
                    )
                connection.rollback()
                return False

            state = connection.execute(
                """
                SELECT last_sequence
                FROM authorization_mirror_state
                WHERE singleton_id = 1
                """
            ).fetchone()

            last_sequence = state["last_sequence"]
            if sequence != last_sequence + 1:
                raise AuthorizationEventError(
                    f"out-of-order event: expected sequence "
                    f"{last_sequence + 1}, received {sequence}"
                )

            current = connection.execute(
                """
                SELECT owner_id, claim_generation, claim_id,
                       lease_expires_at, revoked_at
                FROM rag_authorizations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            event_type = event["event_type"]

            if event_type == "claim":
                if current is not None:
                    current_generation = current["claim_generation"]

                    if generation < current_generation:
                        raise AuthorizationEventError(
                            "stale claim_generation"
                        )

                    if generation == current_generation:
                        if claim_id != current["claim_id"]:
                            raise AuthorizationEventError(
                                "claim_id changed within the same generation"
                            )
                        if event["owner_id"] != current["owner_id"]:
                            raise AuthorizationEventError(
                                "owner_id changed within the same claim"
                            )
                        if lease_expires_at < current["lease_expires_at"]:
                            raise AuthorizationEventError(
                                "claim lease cannot move backwards"
                            )

                        if (
                            generation == current_generation
                            and current["revoked_at"] is not None
                        ):
                            raise AuthorizationEventError(
                                "a revoked claim cannot be reactivated"
                            )

                connection.execute(
                    """
                    INSERT INTO rag_authorizations (
                        job_id, owner_id, claim_generation, claim_id,
                        lease_expires_at, last_sequence, revoked_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, NULL)
                    ON CONFLICT(job_id) DO UPDATE SET
                        owner_id = excluded.owner_id,
                        claim_generation = excluded.claim_generation,
                        claim_id = excluded.claim_id,
                        lease_expires_at = excluded.lease_expires_at,
                        last_sequence = excluded.last_sequence,
                        revoked_at = NULL
                    """,
                    (
                        job_id,
                        event["owner_id"],
                        generation,
                        claim_id,
                        lease_expires_at,
                        sequence,
                    ),
                )

            elif event_type == "renew":
                if current is None:
                    raise AuthorizationEventError(
                        "cannot renew an unknown claim"
                    )

                if current["revoked_at"] is not None:
                    raise AuthorizationEventError(
                        "cannot renew a revoked claim"
                    )

                if (
                    generation != current["claim_generation"]
                    or claim_id != current["claim_id"]
                    or event["owner_id"] != current["owner_id"]
                ):
                    raise AuthorizationEventError(
                        "renew does not match the active claim identity"
                    )

                if lease_expires_at <= current["lease_expires_at"]:
                    raise AuthorizationEventError(
                        "renewal lease must move forward"
                    )

                connection.execute(
                    """
                    UPDATE rag_authorizations
                    SET lease_expires_at = ?, last_sequence = ?
                    WHERE job_id = ?
                    """,
                    (lease_expires_at, sequence, job_id),
                )

            else:  # revoke
                if current is None:
                    raise AuthorizationEventError(
                        "cannot revoke an unknown claim"
                    )

                if current["revoked_at"] is not None:
                    raise AuthorizationEventError(
                        "claim is already revoked"
                    )

                if (
                    generation != current["claim_generation"]
                    or claim_id != current["claim_id"]
                    or event["owner_id"] != current["owner_id"]
                ):
                    raise AuthorizationEventError(
                        "revoke does not match the active claim identity"
                    )

                connection.execute(
                    """
                    UPDATE rag_authorizations
                    SET revoked_at = ?, last_sequence = ?
                    WHERE job_id = ?
                    """,
                    (event["created_at"], sequence, job_id),
                )

            connection.execute(
                """
                INSERT INTO applied_authorization_events (
                    sequence, payload_json
                ) VALUES (?, ?)
                """,
                (sequence, payload),
            )

            connection.execute(
                """
                UPDATE authorization_mirror_state
                SET last_sequence = ?
                WHERE singleton_id = 1
                """,
                (sequence,),
            )

            connection.commit()
            return True

        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get_authorization(self, job_id: str) -> dict[str, Any] | None:
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT job_id, owner_id, claim_generation, claim_id,
                       lease_expires_at, last_sequence, revoked_at
                FROM rag_authorizations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            connection.close()

    def get_last_sequence(self) -> int:
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT last_sequence
                FROM authorization_mirror_state
                WHERE singleton_id = 1
                """
            ).fetchone()
            return row["last_sequence"]
        finally:
            connection.close()