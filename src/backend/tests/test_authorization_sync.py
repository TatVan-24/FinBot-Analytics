from types import SimpleNamespace

import pytest

from rag.indexing.authorization import AuthorizationMirror
from repositories.document_write_contracts import DocumentWriteStatus
from worker.authorization_sync import (
    AuthorizationSyncError,
    IngestionAuthorizationOutboxConsumer,
)


def make_event(
    sequence,
    event_type="claim",
    lease="2026-12-23T01:02:00+00:00",
):
    return {
        "sequence": sequence,
        "event_type": event_type,
        "job_id": "job-1",
        "owner_id": "user-1",
        "claim_generation": 1,
        "claim_id": "claim-a",
        "lease_expires_at": lease,
        "created_at": "2026-12-23T01:00:00+00:00",
        "delivered_at": None,
    }


class FakeOutboxRepository:
    def __init__(self, events):
        self.events = [dict(event) for event in events]
        self.fail_next_ack = False
        self.acknowledged = []

    def list_pending(self, limit=1):
        rows = [
            event for event in self.events
            if event["delivered_at"] is None
        ]
        return SimpleNamespace(
            status=DocumentWriteStatus.UPDATED,
            data=rows[:limit],
        )

    def list_after(self, sequence, limit=1):
        rows = [
            event for event in self.events
            if event["sequence"] > sequence
        ]
        return SimpleNamespace(
            status=DocumentWriteStatus.UPDATED,
            data=rows[:limit],
        )

    def acknowledge(self, sequence):
        if self.fail_next_ack:
            self.fail_next_ack = False
            return SimpleNamespace(
                status=DocumentWriteStatus.INVALID_TRANSITION,
                data=None,
            )

        for event in self.events:
            if event["sequence"] == sequence:
                event["delivered_at"] = (
                    event["delivered_at"]
                    or "2026-12-23T01:05:00+00:00"
                )
                self.acknowledged.append(sequence)
                return SimpleNamespace(
                    status=DocumentWriteStatus.UPDATED,
                    data=dict(event),
                )

        return SimpleNamespace(
            status=DocumentWriteStatus.JOB_NOT_FOUND,
            data=None,
        )


@pytest.fixture
def setup_consumer(tmp_path):
    events = [
        make_event(1),
        make_event(
            2,
            event_type="renew",
            lease="2026-12-23T01:04:00+00:00",
        ),
    ]
    repo = FakeOutboxRepository(events)
    mirror = AuthorizationMirror(tmp_path / "index.db")
    consumer = IngestionAuthorizationOutboxConsumer(repo, mirror)
    return repo, mirror, consumer


def test_drain_applies_events_in_sequence_and_acknowledges(setup_consumer):
    repo, mirror, consumer = setup_consumer

    assert consumer.drain() == 2

    assert mirror.get_last_sequence() == 2
    assert mirror.get_authorization("job-1")["lease_expires_at"] == (
        "2026-12-23T01:04:00+00:00"
    )
    assert repo.acknowledged == [1, 2]


def test_ack_failure_is_retried_without_reapplying_event(setup_consumer):
    repo, mirror, consumer = setup_consumer
    repo.fail_next_ack = True

    with pytest.raises(AuthorizationSyncError):
        consumer.drain()

    # Mirror committed event 1 although Backend ACK failed.
    assert mirror.get_last_sequence() == 1

    # Next drain ACKs event 1, then continues with event 2.
    assert consumer.drain() == 1
    assert mirror.get_last_sequence() == 2
    assert repo.acknowledged == [1, 2]


def test_fresh_mirror_replays_previously_acknowledged_events(tmp_path):
    events = [make_event(1), make_event(
        2,
        event_type="renew",
        lease="2026-12-23T01:04:00+00:00",
    )]
    for event in events:
        event["delivered_at"] = "2026-12-23T01:05:00+00:00"

    repo = FakeOutboxRepository(events)
    mirror = AuthorizationMirror(tmp_path / "fresh-index.db")
    consumer = IngestionAuthorizationOutboxConsumer(repo, mirror)

    assert consumer.drain() == 2
    assert mirror.get_last_sequence() == 2
    assert mirror.get_authorization("job-1") is not None


def test_sequence_gap_stops_without_acknowledging(tmp_path):
    repo = FakeOutboxRepository([make_event(2)])
    mirror = AuthorizationMirror(tmp_path / "index.db")
    consumer = IngestionAuthorizationOutboxConsumer(repo, mirror)

    with pytest.raises(AuthorizationSyncError, match="sequence gap"):
        consumer.drain()

    assert mirror.get_last_sequence() == 0
    assert repo.acknowledged == []