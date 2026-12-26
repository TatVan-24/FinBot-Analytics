import io
import json
import logging

from observability import log_event
from observability.handlers.jsonl import JsonlFormatter
from rag.embedding.schemas import EmbeddingResponse
from rag.embedding.service import EmbeddingService
from worker import runtime


def read_events(action, *, service="worker"):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonlFormatter(service, "test"))

    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        action()
    finally:
        root.removeHandler(handler)
        root.setLevel(previous_level)
        handler.close()

    return [
        json.loads(line)
        for line in stream.getvalue().splitlines()
        if line.strip()
    ]


def test_jsonl_uses_canonical_schema_for_structured_events():
    def action():
        log_event(
            logging.getLogger("test.observability"),
            logging.INFO,
            "job.completed",
            job_id="j1",
            duration_ms=1.5,
        )

    [event] = read_events(action)
    assert event["schema_version"] == 1
    assert event["event"] == "job.completed"
    assert event["service"] == "worker"
    assert event["env"] == "test"
    assert event["log_type"] == "worker"
    assert event["job_id"] == "j1"
    assert event["duration_ms"] == 1.5
    assert event["fields"] == {}


def test_embedding_events_never_contain_the_input_or_vector():
    class Provider:
        def embed(self, texts, input_type):
            return EmbeddingResponse(
                provider="fake",
                model="m",
                dimension=2,
                embeddings=[[0.123456, 1.0] for _ in texts],
            )

    events = read_events(
        lambda: EmbeddingService(Provider()).embed(["SECRET-TEXT"], "query"),
        service="worker",
    )
    structured = [e for e in events if e["event"] != "log"]
    assert [e["event"] for e in structured] == ["embedding.completed"]
    assert structured[0]["log_type"] == "rag"
    assert "SECRET-TEXT" not in json.dumps(events)
    assert "0.123456" not in json.dumps(events)


def test_lost_lease_is_logged_once():
    class Heartbeat:
        def __init__(self, *, on_claim_lost, **_):
            self.lose = on_claim_lost

        def start(self):
            self.lose()

        def stop(self):
            pass

        def join(self, timeout=None):
            pass

    class Stage1:
        def process_claim(self, **_):
            return type("R", (), {"status": "created", "reason": None})()

    runtime_original = runtime.HeartbeatThread
    runtime.HeartbeatThread = Heartbeat
    try:
        worker = runtime.IngestionWorker.__new__(runtime.IngestionWorker)
        worker.worker_id = "w1"
        worker.job_repo = None
        worker.stage1_service = Stage1()
        worker.settings = type(
            "S", (), {"ingestion_worker_heartbeat_join_timeout_seconds": 1}
        )()
        worker.shutdown = type(
            "G",
            (),
            {
                "on_job_start": lambda self, j: None,
                "on_job_done": lambda self, j: None,
            },
        )()
        job = {
            "id": "j1",
            "owner_id": "o",
            "claim_generation": 2,
            "claim_id": "c",
        }

        events = read_events(lambda: worker._process_job(job))
    finally:
        runtime.HeartbeatThread = runtime_original

    names = [event["event"] for event in events]
    assert names.count("lease.lost") == 1
    assert "job.completed" not in names
