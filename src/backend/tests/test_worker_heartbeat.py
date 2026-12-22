
from types import SimpleNamespace
from unittest.mock import Mock
import signal

import pytest

from repositories.document_write_contracts import DocumentWriteStatus
from worker import heartbeat as heartbeat_module
from worker.heartbeat import HeartbeatThread
from worker.shutdown import GracefulShutdown


@pytest.fixture
def heartbeat_settings(monkeypatch):
    monkeypatch.setattr(
        heartbeat_module,
        "get_settings",
        lambda: SimpleNamespace(ingestion_heartbeat_interval_seconds=0),
    )


def test_heartbeat_lost_calls_callback_and_stops(
    heartbeat_settings,
    caplog,
):
    caplog.set_level("WARNING", logger=heartbeat_module.__name__)
    job_repo = Mock()
    job_repo.heartbeat.return_value = SimpleNamespace(
        status=DocumentWriteStatus.INVALID_TRANSITION
    )
    on_claim_lost = Mock()

    thread = HeartbeatThread(
        job_repo=job_repo,
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
        on_claim_lost=on_claim_lost,
    )

    thread.start()
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert thread.is_lost
    assert "event=heartbeat_claim_lost" in caplog.text
    assert "job_id=job-1" in caplog.text
    assert "claim_generation=1" in caplog.text
    assert "claim_id=claim-1" in caplog.text    
    on_claim_lost.assert_called_once()
    job_repo.heartbeat.assert_called_once()


def test_heartbeat_exception_does_not_stop_next_attempt(
    heartbeat_settings,
    caplog,
):
    caplog.set_level("ERROR", logger=heartbeat_module.__name__)
    job_repo = Mock()
    job_repo.heartbeat.side_effect = [
        RuntimeError("temporary database error"),
        SimpleNamespace(status=DocumentWriteStatus.INVALID_TRANSITION),
    ]
    on_claim_lost = Mock()

    thread = HeartbeatThread(
        job_repo=job_repo,
        job_id="job-1",
        owner_id="user-1",
        claim_generation=1,
        claim_id="claim-1",
        on_claim_lost=on_claim_lost,
    )

    thread.start()
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert thread.is_lost
    assert job_repo.heartbeat.call_count == 2
    assert "event=heartbeat_error" in caplog.text
    assert "job_id=job-1" in caplog.text
    assert "claim_generation=1" in caplog.text
    assert "claim_id=claim-1" in caplog.text
    assert "temporary database error" in caplog.text
    on_claim_lost.assert_called_once()


def test_shutdown_signal_enters_draining(caplog):
    caplog.set_level("INFO", logger="worker.shutdown")

    shutdown = GracefulShutdown()

    shutdown._handle_signal(signal.SIGTERM, None)

    assert shutdown.is_draining
    assert "event=shutdown_signal_received" in caplog.text
    assert "state=DRAINING" in caplog.text


def test_shutdown_wait_reports_timeout_and_completion():
    shutdown = GracefulShutdown()
    shutdown.on_job_start("job-1")

    assert shutdown.wait_for_current_job(timeout=0.01) is False

    shutdown.on_job_done("job-1")

    assert shutdown.wait_for_current_job(timeout=0.01) is True
