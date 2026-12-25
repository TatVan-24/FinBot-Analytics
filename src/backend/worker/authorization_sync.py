from typing import Any

from repositories.document_write_contracts import DocumentWriteStatus
from repositories.ingestion_authorization_outbox_repository import (
    IngestionAuthorizationOutboxRepository,
)
from rag.indexing.authorization import AuthorizationMirror


class AuthorizationSyncError(OSError):
    """Authorization synchronization failed; the job must not enter Stage 2."""


class IngestionAuthorizationOutboxConsumer:
    """Synchronize Backend authorization events into the RAG-owned mirror."""

    def __init__(
        self,
        outbox_repo: IngestionAuthorizationOutboxRepository,
        authorization_mirror: AuthorizationMirror,
    ) -> None:
        self.outbox_repo = outbox_repo
        self.authorization_mirror = authorization_mirror

    @staticmethod
    def _require_updated(result: Any, operation: str) -> None:
        if result.status != DocumentWriteStatus.UPDATED:
            raise AuthorizationSyncError(
                f"Outbox {operation} failed: {result.status}"
            )

    def drain(self) -> int:
        """Apply events in strict sequence and ACK only after mirror commit."""
        processed = 0

        while True:
            pending_result = self.outbox_repo.list_pending(limit=1)
            self._require_updated(pending_result, "list_pending")

            pending = pending_result.data or []
            cursor = self.authorization_mirror.get_last_sequence()

            # Recover an ACK that failed after the mirror had committed.
            if pending and pending[0]["sequence"] <= cursor:
                ack_result = self.outbox_repo.acknowledge(
                    pending[0]["sequence"]
                )
                self._require_updated(ack_result, "acknowledge")
                continue

            # Read retained history, not only pending rows. This allows a
            # fresh mirror to replay events that were previously ACKed.
            history_result = self.outbox_repo.list_after(
                sequence=cursor,
                limit=1,
            )
            self._require_updated(history_result, "list_after")

            history = history_result.data or []

            if not history:
                if pending:
                    raise AuthorizationSyncError(
                        "Outbox sequence gap: pending event exists "
                        "but no next historical event was found."
                    )
                return processed

            event = history[0]
            expected_sequence = cursor + 1

            if event["sequence"] != expected_sequence:
                raise AuthorizationSyncError(
                    "Outbox sequence gap: "
                    f"expected {expected_sequence}, "
                    f"received {event['sequence']}."
                )

            try:
                self.authorization_mirror.apply_event(event)
            except Exception as exc:
                raise AuthorizationSyncError(
                    "Could not apply authorization event "
                    f"{event['sequence']}."
                ) from exc

            # apply_event commits before returning. ACK is deliberately later.
            ack_result = self.outbox_repo.acknowledge(
                event["sequence"]
            )
            self._require_updated(ack_result, "acknowledge")

            processed += 1