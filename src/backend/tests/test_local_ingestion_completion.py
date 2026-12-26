"""Upload -> automatic admission -> worker -> retrieval, plus PDF and deletion."""

from core.database import get_db
from services.deletion.service import DeletionService
from services.ingestion_batch_service import IngestionBatchService
from tests.test_pipeline_api_worker_e2e import (  # noqa: F401  (env is a fixture)
    env, retrieval, run_worker, send, status_of, upload,
)
from worker import runtime


def make_pdf(*pages: str) -> bytes:
    """Minimal valid PDF; an empty string gives a page without a text layer."""
    count = len(pages)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def upload_pdf(client, content):
    return client.post(
        "/api/v1/documents", files={"file": ("r.pdf", content, "application/pdf")}
    )


def admit_and_run():
    IngestionBatchService().admit_queued_jobs()
    return run_worker()


def test_upload_during_active_batch_waits_then_is_admitted(env):
    client, _ = env
    first = upload(client, "a.txt", "Revenue increased.")
    service = IngestionBatchService()
    assert service.admit_queued_jobs()
    second = upload(client, "b.txt", "Costs were stable.")
    assert service.admit_queued_jobs() is None  # namespace is busy

    run_worker()
    assert status_of(client, second)["status"] == "uploaded"
    admit_and_run()
    assert status_of(client, first)["status"] == "ready"
    assert status_of(client, second)["status"] == "ready"


def test_pdf_is_searchable_and_keeps_page_numbers(env):
    client, _ = env
    response = upload_pdf(client, make_pdf("Revenue increased.", "", "Costs fell."))
    assert response.status_code == 201, response.text
    document_id = response.json()["id"]
    admit_and_run()

    assert status_of(client, document_id)["status"] == "ready"
    with get_db() as db:
        metadata = db.execute(
            "SELECT metadata_json FROM chunks WHERE document_id = ?", (document_id,)
        ).fetchall()
    assert '"page_numbers": [1, 3]' in metadata[0]["metadata_json"]
    cid, mid = send(client, "revenue?")
    cited = retrieval(client, cid, mid).json()["citations"]
    assert {c["document_id"] for c in cited} == {document_id}


def test_scanned_and_damaged_pdf_fail_instead_of_ready(env):
    client, _ = env
    scanned = upload_pdf(client, make_pdf("")).json()["id"]
    damaged = upload_pdf(client, b"%PDF-1.4\ngarbage").json()["id"]
    admit_and_run()
    for document_id in (scanned, damaged):
        assert status_of(client, document_id)["status"] == "failed"
    assert "no extractable text" in status_of(client, scanned)["failure_reason"]
    assert upload_pdf(client, b"not a pdf").status_code == 422


def test_deletion_drains_unbatched_job_and_worker_resumes_it(env):
    client, _ = env
    old = upload(client, "old.txt", "Old figures.")
    admit_and_run()
    waiting = upload(client, "new.txt", "New figures.")

    confirmation = client.post(f"/api/v1/documents/{old}/deletion-confirmation").json()
    with get_db() as db:
        owner = db.execute(
            "SELECT owner_id FROM documents WHERE id = ?", (old,)
        ).fetchone()[0]
    result = DeletionService().confirm_and_execute(old, owner, confirmation["lock_token"])
    assert result["status"] == "pending"

    worker = admit_and_run()
    worker._recover()

    assert status_of(client, waiting)["status"] == "ready"
    assert client.get(f"/api/v1/documents/{old}").status_code == 404


def test_stale_provisioning_batch_is_released(env, monkeypatch):
    client, _ = env
    upload(client, "a.txt", "Revenue.")
    service = IngestionBatchService()

    def crash(**_):
        raise KeyboardInterrupt  # not handled: simulates the process dying

    monkeypatch.setattr(service, "_provision_generation", crash)
    try:
        service.admit_queued_jobs()
    except KeyboardInterrupt:
        pass
    assert IngestionBatchService().admit_queued_jobs() is None
    assert service.release_stale_provisioning(older_than_seconds=-1) == 1
    assert IngestionBatchService().admit_queued_jobs()


def test_damaged_pdf_fails_on_first_attempt_without_retry(env):
    client, _ = env
    document_id = upload_pdf(client, b"%PDF-1.4\ngarbage").json()["id"]
    admit_and_run()
    with get_db() as db:
        job = db.execute(
            "SELECT status, attempt FROM ingestion_jobs WHERE document_id = ?",
            (document_id,),
        ).fetchone()
    assert (job["status"], job["attempt"]) == ("failed", 1)


def test_idle_worker_checks_admission_once_per_poll(env, monkeypatch):
    worker = runtime.IngestionWorker("poll-worker")
    calls = {"admit": 0, "sleep": 0}

    def admit():
        calls["admit"] += 1
        return True

    def sleep(_):
        calls["sleep"] += 1
        if calls["sleep"] == 3:
            worker.shutdown._draining = True

    monkeypatch.setattr(worker, "_admit_queued_jobs", admit)
    monkeypatch.setattr(runtime.time, "sleep", sleep)
    worker.run_forever()
    assert calls == {"admit": 3, "sleep": 3}
