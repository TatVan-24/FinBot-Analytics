
import pytest

from rag.indexing.authorization import (
    AuthorizationEventError,
    AuthorizationMirror,
)


@pytest.fixture
def mirror(tmp_path):
    return AuthorizationMirror(tmp_path / "index.db")


def event(
    sequence,
    event_type="claim",
    generation=1,
    claim_id="claim-a",
    lease="2026-12-23T01:02:00+00:00",
):
    return {
        "sequence": sequence,
        "event_type": event_type,
        "job_id": "job-1",
        "owner_id": "user-1",
        "claim_generation": generation,
        "claim_id": claim_id,
        "lease_expires_at": lease,
    }


def test_claim_event_is_applied(mirror):
    assert mirror.apply_event(event(1)) is True

    auth = mirror.get_authorization("job-1")
    assert auth["claim_generation"] == 1
    assert auth["claim_id"] == "claim-a"
    assert mirror.get_last_sequence() == 1


def test_identical_retry_is_idempotent(mirror):
    claim = event(1)

    assert mirror.apply_event(claim) is True
    assert mirror.apply_event(claim) is False
    assert mirror.get_last_sequence() == 1


def test_same_sequence_with_different_payload_is_rejected(mirror):
    mirror.apply_event(event(1))

    conflicting_retry = event(1, claim_id="different-claim")
    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(conflicting_retry)

    assert mirror.get_last_sequence() == 1


def test_out_of_order_event_does_not_advance_cursor(mirror):
    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(event(2))

    assert mirror.get_last_sequence() == 0
    assert mirror.get_authorization("job-1") is None

    # Event 1 can still be applied after the failed attempt.
    assert mirror.apply_event(event(1)) is True
    assert mirror.get_last_sequence() == 1


def test_newer_claim_generation_replaces_old_claim(mirror):
    mirror.apply_event(event(1))

    assert mirror.apply_event(
        event(
            2,
            generation=2,
            claim_id="claim-b",
        )
    ) is True

    auth = mirror.get_authorization("job-1")
    assert auth["claim_generation"] == 2
    assert auth["claim_id"] == "claim-b"


def test_stale_claim_generation_is_rejected(mirror):
    mirror.apply_event(event(1, generation=2, claim_id="claim-b"))

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            event(2, generation=1, claim_id="claim-a")
        )

    assert mirror.get_last_sequence() == 1
    assert mirror.get_authorization("job-1")["claim_generation"] == 2


def test_renew_requires_exact_claim_identity(mirror):
    mirror.apply_event(event(1))

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            event(
                2,
                event_type="renew",
                generation=1,
                claim_id="wrong-claim",
                lease="2026-12-23T01:03:00+00:00",
            )
        )

    assert mirror.get_last_sequence() == 1


def test_renew_requires_later_expiration(mirror):
    mirror.apply_event(event(1))

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            event(
                2,
                event_type="renew",
                lease="2026-12-23T01:02:00+00:00",
            )
        )

    assert mirror.get_last_sequence() == 1


def test_valid_renewal_updates_expiration(mirror):
    mirror.apply_event(event(1))

    mirror.apply_event(
        event(
            2,
            event_type="renew",
            lease="2026-12-23T01:03:00+00:00",
        )
    )

    auth = mirror.get_authorization("job-1")
    assert auth["lease_expires_at"] == "2026-12-23T01:03:00+00:00"
    assert auth["last_sequence"] == 2

def revoke_event(sequence, generation=1, claim_id="claim-a"):
    return {
        **event(sequence, generation=generation, claim_id=claim_id),
        "event_type": "revoke",
        "created_at": "2026-12-23T01:01:00+00:00",
    }


def test_revoke_disables_matching_claim(mirror):
    mirror.apply_event(event(1))

    assert mirror.apply_event(revoke_event(2)) is True

    auth = mirror.get_authorization("job-1")
    assert auth["revoked_at"] == "2026-12-23T01:01:00+00:00"
    assert auth["last_sequence"] == 2


def test_revoke_retry_is_idempotent(mirror):
    mirror.apply_event(event(1))
    revoked = revoke_event(2)

    assert mirror.apply_event(revoked) is True
    assert mirror.apply_event(revoked) is False
    assert mirror.get_last_sequence() == 2


def test_revoke_rejects_wrong_claim_identity(mirror):
    mirror.apply_event(event(1))

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            revoke_event(2, claim_id="old-or-wrong-claim")
        )

    assert mirror.get_last_sequence() == 1
    assert mirror.get_authorization("job-1")["revoked_at"] is None


def test_revoked_claim_cannot_be_renewed(mirror):
    mirror.apply_event(event(1))
    mirror.apply_event(revoke_event(2))

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            event(
                3,
                event_type="renew",
                lease="2026-12-23T01:03:00+00:00",
            )
        )

    assert mirror.get_last_sequence() == 2


def test_new_generation_can_replace_revoked_claim(mirror):
    mirror.apply_event(event(1))
    mirror.apply_event(revoke_event(2))

    mirror.apply_event(
        event(3, generation=2, claim_id="claim-b")
    )

    auth = mirror.get_authorization("job-1")
    assert auth["claim_generation"] == 2
    assert auth["claim_id"] == "claim-b"
    assert auth["revoked_at"] is None
    assert auth["last_sequence"] == 3


def test_old_claim_cannot_reactivate_after_new_generation(mirror):
    mirror.apply_event(event(1))
    mirror.apply_event(revoke_event(2))
    mirror.apply_event(
        event(3, generation=2, claim_id="claim-b")
    )

    with pytest.raises(AuthorizationEventError):
        mirror.apply_event(
            event(4, generation=1, claim_id="claim-a")
        )

    assert mirror.get_last_sequence() == 3
    assert mirror.get_authorization("job-1")["claim_id"] == "claim-b"
