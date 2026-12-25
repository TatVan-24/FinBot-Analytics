"""Test helper: bind a queued job to a queued batch, as admission does."""

from core.database import get_db


def admit_to_batch(job_id: str) -> None:
    batch_id = f"batch-{job_id}"
    generation_id = f"gen-{job_id}"
    with get_db() as db:
        job = db.execute(
            "SELECT * FROM ingestion_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        db.execute(
            "INSERT INTO ingestion_batches (id, owner_id, namespace_id, "
            "generation_id, status, compatibility_json, created_at, updated_at) "
            "VALUES (?, ?, 'default', ?, 'queued', '{}', ?, ?)",
            (batch_id, job["owner_id"], generation_id,
             job["created_at"], job["created_at"]),
        )
        db.execute(
            "INSERT INTO ingestion_batch_documents (batch_id, document_id, "
            "owner_id, job_id, status, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            (batch_id, job["document_id"], job["owner_id"], job_id,
             job["created_at"]),
        )
        db.execute(
            "UPDATE ingestion_jobs SET batch_id = ?, generation_id = ? "
            "WHERE id = ?",
            (batch_id, generation_id, job_id),
        )
