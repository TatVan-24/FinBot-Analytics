"""Upload -> batch -> real worker -> message -> citations, through the API.

Only the embedding provider is faked (no network).
"""

import time

import pytest
from fastapi.testclient import TestClient

from api.dependencies.auth import get_current_user_id
from app import app
from core.config import get_settings
from core.database import get_db, init_db
from rag.embedding.config import get_embedding_settings
from rag.embedding.nvidia_provider import NvidiaEmbeddingProvider
from rag.embedding.schemas import EmbeddingResponse
from worker import runtime


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr("core.database.DATABASE_PATH", tmp_path / "app.db")
    monkeypatch.setattr("rag.indexing.store.DEFAULT_INDEX_DB", tmp_path / "index.db")
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_directory", tmp_path / "uploads")
    monkeypatch.setattr(settings, "archive_directory", tmp_path / "archives")

    embedding = get_embedding_settings()
    # The fixture mocks NvidiaEmbeddingProvider.embed.
    monkeypatch.setattr(embedding, "provider", "nvidia")
    monkeypatch.setattr(embedding, "model_name", "fake-model")
    monkeypatch.setattr(embedding, "dimension", 3)
    monkeypatch.setattr(embedding, "api_key", _secret())

    state = {"model": "fake-model", "delay": 0.0}

    def embed(self, texts, input_type):
        if input_type == "document":
            if any("POISON" in text for text in texts):
                raise RuntimeError("unreadable content")
            time.sleep(state["delay"])
        return EmbeddingResponse(
            provider="nvidia",
            model=state["model"],
            dimension=3,
            embeddings=[[1.0, 0.5, 0.25] for _ in texts],
        )

    monkeypatch.setattr(NvidiaEmbeddingProvider, "embed", embed)
    init_db()
    yield TestClient(app), state
    app.dependency_overrides.clear()


def _secret():
    from pydantic import SecretStr

    return SecretStr("test-key")


def upload(client, name, text):
    response = client.post(
        "/api/v1/documents", files={"file": (name, text.encode(), "text/plain")}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_batch(client, *ids):
    response = client.post("/api/v1/ingestion-batches", json={"document_ids": list(ids)})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def run_worker():
    worker = runtime.IngestionWorker("e2e-worker")  # real __init__
    worker._recover()
    while True:
        claim = worker.job_repo.claim_next_job()
        if claim.data is None:
            return worker
        worker._process_job(claim.data)


def send(client, content):
    conversation = client.get("/api/v1/conversations/current")
    if conversation.status_code != 200:
        conversation = client.post("/api/v1/conversations", json={})
    cid = conversation.json()["id"]
    response = client.post(
        f"/api/v1/conversations/{cid}/messages",
        json={"role": "user", "content": content},
    )
    assert response.status_code == 201, response.text
    return cid, response.json()["id"]


def retrieval(client, cid, mid):
    return client.get(f"/api/v1/conversations/{cid}/messages/{mid}/retrieval")


def status_of(client, document_id):
    return client.get(f"/api/v1/documents/{document_id}").json()


def test_upload_to_citations_and_isolation(env):
    client, _ = env
    first = upload(client, "a.txt", "Revenue increased by 10 percent.")
    make_batch(client, first)
    run_worker()
    second = upload(client, "b.txt", "Operating costs remained stable.")
    make_batch(client, second)
    run_worker()

    cid, mid = send(client, "How did revenue change?")
    run = retrieval(client, cid, mid).json()

    assert run["status"] == "completed"
    assert {c["document_id"] for c in run["citations"]} == {first, second}
    assert all(c["text"] for c in run["citations"])

    app.dependency_overrides[get_current_user_id] = lambda: "someone-else"
    assert retrieval(client, cid, mid).status_code == 404


def test_broken_file_leaves_batch_and_good_file_is_searchable(env):
    client, _ = env
    good = upload(client, "good.txt", "Revenue increased.")
    bad = upload(client, "bad.txt", "POISON")
    batch = make_batch(client, good, bad)
    run_worker()

    detail = client.get(f"/api/v1/ingestion-batches/{batch}").json()
    assert detail["status"] == "completed"
    assert [m["document_id"] for m in detail["members"]] == [good]
    assert status_of(client, bad)["status"] == "failed"
    assert "unreadable" in status_of(client, bad)["failure_reason"]

    cid, mid = send(client, "revenue?")
    cited = {c["document_id"] for c in retrieval(client, cid, mid).json()["citations"]}
    assert cited == {good}
    make_batch(client, upload(client, "next.txt", "More text."))


def test_batch_with_only_broken_files_is_removed(env):
    client, _ = env
    batch = make_batch(client, upload(client, "bad.txt", "POISON"))
    run_worker()

    assert client.get(f"/api/v1/ingestion-batches/{batch}").status_code == 404
    make_batch(client, upload(client, "next.txt", "Fine text."))
    run_worker()


def test_model_change_is_an_error_not_an_empty_result(env):
    client, state = env
    make_batch(client, upload(client, "a.txt", "Revenue increased."))
    run_worker()
    state["model"] = "another-model"

    cid, mid = send(client, "revenue?")
    run = retrieval(client, cid, mid).json()
    assert run["status"] == "failed"
    assert run["error_code"] == "EMBEDDING_GENERATION_MISMATCH"

    direct = client.post(f"/api/v1/conversations/{cid}/retrieve", json={"query": "x"})
    assert direct.status_code == 409


def test_slow_embedding_survives_original_lease(env, monkeypatch):
    client, state = env
    monkeypatch.setattr(get_settings(), "ingestion_lease_seconds", 4)
    state["delay"] = 5.0
    document = upload(client, "a.txt", "Revenue increased.")
    make_batch(client, document)
    run_worker()

    assert status_of(client, document)["status"] == "ready"


def test_crashed_worker_job_is_recovered(env):
    client, _ = env
    document = upload(client, "a.txt", "Revenue increased.")
    make_batch(client, document)
    crashed = runtime.IngestionWorker("crashed")
    assert crashed.job_repo.claim_next_job().data is not None
    with get_db() as db:
        db.execute(
            "UPDATE ingestion_jobs SET lease_expires_at = "
            "'2000-01-01T00:00:00+00:00'"
        )

    run_worker()

    assert status_of(client, document)["status"] == "ready"


def test_indexed_document_can_be_deleted(env):
    client, _ = env
    document = upload(client, "a.txt", "Revenue increased.")
    make_batch(client, document)
    run_worker()
    cid, mid = send(client, "revenue?")

    token = client.post(
        f"/api/v1/documents/{document}/deletion-confirmation"
    ).json()["lock_token"]
    result = client.request(
        "DELETE", f"/api/v1/documents/{document}", json={"lock_token": token}
    )

    assert result.json()["status"] == "completed", result.text
    assert retrieval(client, cid, mid).json()["citations"] == []


def test_batch_stuck_before_the_fix_is_released(env):
    client, _ = env
    document = upload(client, "a.txt", "Revenue increased.")
    batch = make_batch(client, document)
    # Shape left by the old failure path: failed job still a batch member.
    with get_db() as db:
        db.execute("UPDATE ingestion_jobs SET status = 'failed'")
        db.execute("UPDATE documents SET status = 'failed'")
        db.execute("UPDATE ingestion_batch_documents SET status = 'indexed'")

    run_worker()

    assert client.get(f"/api/v1/ingestion-batches/{batch}").status_code == 404
