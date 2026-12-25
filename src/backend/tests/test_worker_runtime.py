from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryReason,
)
from worker.failure_classifier import ErrorCategory
from worker import runtime


def make_job(**overrides):
    job = {
        "id": "job-1",
        "document_id": "document-1",
        "owner_id": "user-1",
        "claim_generation": 1,
        "claim_id": "claim-uuid-1",
        "lease_expires_at": "2026-12-22T10:00:00+00:00",
        "attempt": 1,
        "batch_id": "batch-test-1",
        "generation_id": "gen-test-1",
        "batch_id": "batch-1",
        "generation_id": "generation-1",
    }
    job.update(overrides)
    return job


def make_worker(monkeypatch):
    worker = runtime.IngestionWorker.__new__(runtime.IngestionWorker)

    worker.worker_id = "worker-1"
    worker.namespace = "default"
    worker.settings = SimpleNamespace(
        ingestion_max_attempts=3,
        ingestion_heartbeat_interval_seconds=30,
        ingestion_worker_heartbeat_join_timeout_seconds=5,
    )
    worker.job_repo = Mock()
    worker.stage1_service = Mock()
    worker.authorization_consumer = Mock()
    worker.authorization_consumer.drain.return_value = 0    
    worker.stage2_service = Mock()
    worker.shutdown = Mock()

    worker.stage1_service.process_claim.return_value = SimpleNamespace(
        status=DocumentWriteStatus.CREATED,
        reason=None,
    )
    worker.job_repo.validate_claim.return_value = SimpleNamespace(
        status=DocumentWriteStatus.VALIDATED,
        reason=None,
    )
    worker.job_repo.finalize_ingestion_claim.return_value = SimpleNamespace(
        status=DocumentWriteStatus.UPDATED,
        data=None,
    )

    heartbeat_instances = []

    class FakeHeartbeat:
        def __init__(self, **kwargs):
            self.on_claim_lost = kwargs["on_claim_lost"]
            self.started = False
            self.stopped = False
            self.join_timeout = None
            heartbeat_instances.append(self)

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True

        def join(self, timeout=None):
            self.join_timeout = timeout

    monkeypatch.setattr(runtime, "HeartbeatThread", FakeHeartbeat)

    return worker, heartbeat_instances


def test_process_job_completes_successful_pipeline(monkeypatch):
    worker, heartbeats = make_worker(monkeypatch)

    worker._process_job(make_job())

    worker.stage1_service.process_claim.assert_called_once()
    worker.job_repo.validate_claim.assert_called_once()
    worker.stage2_service.process_stage2.assert_called_once()
    worker.job_repo.finalize_ingestion_claim.assert_called_once()

    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()
    worker.authorization_consumer.drain.assert_called_once()

    assert heartbeats[0].started
    assert heartbeats[0].stopped
    assert heartbeats[0].join_timeout == 5
    worker.shutdown.on_job_done.assert_called_once_with("job-1")


def test_process_job_does_not_finalize_after_claim_lost_in_stage2(monkeypatch):
    worker, heartbeats = make_worker(monkeypatch)

    def lose_claim_during_stage2(**kwargs):
        heartbeats[0].on_claim_lost()

    worker.stage2_service.process_stage2.side_effect = lose_claim_during_stage2

    worker._process_job(make_job())

    worker.job_repo.finalize_ingestion_claim.assert_not_called()
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    "reason",
    [
        RepositoryReason.CLAIM_EXPIRED,
        RepositoryReason.CLAIM_MISMATCH,
    ],
)
def test_process_job_aborts_when_stage1_reports_lost_claim(
    monkeypatch,
    reason,
):
    worker, _ = make_worker(monkeypatch)
    worker.stage1_service.process_claim.return_value = SimpleNamespace(
        status=DocumentWriteStatus.INVALID_TRANSITION,
        reason=reason,
    )

    worker._process_job(make_job())

    worker.stage2_service.process_stage2.assert_not_called()
    worker.job_repo.finalize_ingestion_claim.assert_not_called()
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


def test_handle_failure_skips_terminal_operation_when_claim_lost(monkeypatch):
    worker, _ = make_worker(monkeypatch)

    worker._handle_failure(
        job=make_job(),
        stage="processing",
        error_category=ErrorCategory.PERMANENT,
        error_message="Invalid document",
        claim_lost_flag={"lost": True},
    )

    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    ("category", "expected_method"),
    [
        (ErrorCategory.PERMANENT, "fail_ingestion_claim"),
        (ErrorCategory.UNEXPECTED, "fail_ingestion_claim"),
        (ErrorCategory.TRANSIENT, "retry_ingestion_claim"),
    ],
)
def test_handle_failure_selects_terminal_operation(
    monkeypatch,
    category,
    expected_method,
):
    worker, _ = make_worker(monkeypatch)

    worker._handle_failure(
        job=make_job(attempt=1),
        stage="processing",
        error_category=category,
        error_message="Test failure",
        claim_lost_flag={"lost": False},
    )

    getattr(worker.job_repo, expected_method).assert_called_once()

    other_method = (
        "retry_ingestion_claim"
        if expected_method == "fail_ingestion_claim"
        else "fail_ingestion_claim"
    )
    getattr(worker.job_repo, other_method).assert_not_called()


def test_handle_failure_fails_transient_error_at_max_attempts(monkeypatch):
    worker, _ = make_worker(monkeypatch)

    worker._handle_failure(
        job=make_job(attempt=3),
        stage="processing",
        error_category=ErrorCategory.TRANSIENT,
        error_message="Provider unavailable",
        claim_lost_flag={"lost": False},
    )

    worker.job_repo.fail_ingestion_claim.assert_called_once()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    "persisted_job",
    [
        None,
        {
            "status": "running",
            "claim_generation": 2,
            "claim_id": "new-claim",
        },
        {
            "status": "succeeded",
            "claim_generation": 1,
            "claim_id": None,
        },
        {
            "status": "running",
            "claim_generation": 1,
            "claim_id": "claim-uuid-1",
        },
    ],
)
def test_handle_infrastructure_failure_never_writes_terminal_state(
    monkeypatch,
    persisted_job,
):
    worker, _ = make_worker(monkeypatch)
    worker.job_repo.get_by_id.return_value = persisted_job

    worker._handle_failure(
        job=make_job(),
        stage="processing",
        error_category=ErrorCategory.INFRASTRUCTURE,
        error_message="Database unavailable",
        claim_lost_flag={"lost": False},
    )

    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    "reason",
    [
        RepositoryReason.CLAIM_EXPIRED,
        RepositoryReason.CLAIM_MISMATCH,
    ],
)
def test_process_job_aborts_before_stage2_when_preflight_claim_lost(
    monkeypatch,
    reason,
):
    worker, _ = make_worker(monkeypatch)
    worker.job_repo.validate_claim.return_value = SimpleNamespace(
        status=DocumentWriteStatus.INVALID_TRANSITION,
        reason=reason,
    )

    worker._process_job(make_job())

    worker.stage2_service.process_stage2.assert_not_called()
    worker.job_repo.finalize_ingestion_claim.assert_not_called()
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        DocumentWriteStatus.DOCUMENT_LOCKED,
        DocumentWriteStatus.USER_DOCUMENTS_LOCKED,
        DocumentWriteStatus.JOB_NOT_FOUND,
    ],
)
def test_process_job_aborts_when_stage1_is_blocked(
    monkeypatch,
    status,
):
    worker, _ = make_worker(monkeypatch)
    worker.stage1_service.process_claim.return_value = SimpleNamespace(
        status=status,
        reason=None,
    )

    worker._process_job(make_job())

    worker.stage2_service.process_stage2.assert_not_called()
    worker.job_repo.finalize_ingestion_claim.assert_not_called()
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


def test_handle_infrastructure_failure_when_reconciliation_raises(
    monkeypatch,
):
    worker, _ = make_worker(monkeypatch)
    worker.job_repo.get_by_id.side_effect = RuntimeError(
        "Database temporarily unavailable"
    )

    worker._handle_failure(
        job=make_job(),
        stage="processing",
        error_category=ErrorCategory.INFRASTRUCTURE,
        error_message="Database unavailable",
        claim_lost_flag={"lost": False},
    )

    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


def test_process_job_does_not_treat_rejected_finalize_as_success(
    monkeypatch,
    caplog,
):
    worker, _ = make_worker(monkeypatch)
    worker.job_repo.finalize_ingestion_claim.return_value = (
        SimpleNamespace(
            status=DocumentWriteStatus.INVALID_TRANSITION,
            data=None,
        )
    )

    worker._process_job(make_job())

    assert "Finalize rejected for job job-1" in caplog.text
    assert "finalized successfully" not in caplog.text
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()


@pytest.mark.parametrize(
    ("category", "method", "success_message"),
    [
        (
            ErrorCategory.PERMANENT,
            "fail_ingestion_claim",
            "marked failed",
        ),
        (
            ErrorCategory.TRANSIENT,
            "retry_ingestion_claim",
            "queued for retry",
        ),
    ],
)
def test_handle_failure_does_not_report_success_when_repository_rejects(
    monkeypatch,
    caplog,
    category,
    method,
    success_message,
):
    worker, _ = make_worker(monkeypatch)
    getattr(worker.job_repo, method).return_value = SimpleNamespace(
        status=DocumentWriteStatus.INVALID_TRANSITION,
        data=None,
    )

    worker._handle_failure(
        job=make_job(attempt=1),
        stage="processing",
        error_category=category,
        error_message="Test failure",
        claim_lost_flag={"lost": False},
    )

    getattr(worker.job_repo, method).assert_called_once()
    assert "Terminal operation rejected for job job-1" in caplog.text
    assert success_message not in caplog.text


def test_handle_failure_retries_transient_error_before_max_attempts(
    monkeypatch,
):
    worker, _ = make_worker(monkeypatch)

    worker._handle_failure(
        job=make_job(attempt=2),
        stage="processing",
        error_category=ErrorCategory.TRANSIENT,
        error_message="Provider unavailable",
        claim_lost_flag={"lost": False},
    )

    worker.job_repo.retry_ingestion_claim.assert_called_once()
    worker.job_repo.fail_ingestion_claim.assert_not_called()

@pytest.mark.parametrize(
    ("drain_completed", "expected_log", "unexpected_log"),
    [
        (
            True,
            "Worker shutdown complete.",
            "Worker shutdown drain timed out",
        ),
        (
            False,
            "Worker shutdown drain timed out",
            "Worker shutdown complete.",
        ),
    ],
)
def test_run_forever_reports_shutdown_drain_result(
    monkeypatch,
    caplog,
    drain_completed,
    expected_log,
    unexpected_log,
):
    caplog.set_level("INFO", logger=runtime.__name__)
    worker, _ = make_worker(monkeypatch)

    worker.settings.ingestion_worker_poll_interval_seconds = 0
    worker.settings.ingestion_worker_drain_timeout_seconds = 10

    class FakeShutdown:
        def __init__(self):
            self.draining = False

        @property
        def is_draining(self):
            if self.draining:
                return True

            self.draining = True
            return False

        def wait_for_current_job(self, timeout=None):
            assert timeout == 10
            return drain_completed

    worker.shutdown = FakeShutdown()

    worker.job_repo.claim_next_job.return_value = SimpleNamespace(
        status=DocumentWriteStatus.JOB_NOT_FOUND,
        data=None,
    )

    monkeypatch.setattr(runtime.time, "sleep", lambda _: None)

    worker.run_forever()

    assert expected_log in caplog.text
    assert unexpected_log not in caplog.text

def test_process_job_aborts_stage2_when_authorization_sync_fails(
    monkeypatch,
):
    from worker.authorization_sync import AuthorizationSyncError

    worker, _ = make_worker(monkeypatch)
    worker.authorization_consumer.drain.side_effect = (
        AuthorizationSyncError("RAG mirror unavailable")
    )

    worker._process_job(make_job())

    worker.authorization_consumer.drain.assert_called_once()
    worker.stage2_service.process_stage2.assert_not_called()
    worker.job_repo.finalize_ingestion_claim.assert_not_called()
    worker.job_repo.fail_ingestion_claim.assert_not_called()
    worker.job_repo.retry_ingestion_claim.assert_not_called()