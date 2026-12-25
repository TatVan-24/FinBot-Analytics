
import sqlite3
from datetime import datetime, timezone

import pytest

import core.database as database
from tests.admission import admit_to_batch
from core.database import get_db, init_db
from repositories.chunk_repository import ChunkRepository
from repositories.deletion_operation_repository import DeletionOperationRepository
from repositories.document_lock_repository import DocumentLockRepository
from repositories.document_repository import DocumentRepository
from repositories.ingestion_job_repository import IngestionJobRepository
from services.deletion.purge_service import PurgeService
from services.deletion.service import DeletionService
from services.documents.service import DocumentService
from storage.archive_storage import LocalArchiveStorage
from storage.local_file_storage import LocalFileStorage
from rag.indexing.store import SQLiteIndexStore


@pytest.fixture
def deletion_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "app.db")
    init_db()

    source_storage = LocalFileStorage(tmp_path / "uploads")
    archive_storage = LocalArchiveStorage(tmp_path / "archives")
    documents = DocumentRepository()
    document_service = DocumentService(
        repository=documents,
        storage=source_storage,
    )

    document = document_service.upload_document(
        owner_id="owner-1",
        filename="source.txt",
        content=b"source data to preserve",
    )

    now = "2026-12-16T10:00:00+00:00"

    # upload_document() now automatically creates an ingestion job.
    # Remove that job because each deletion test controls its own job state.
    with get_db() as db:
        db.execute(
            """
            DELETE FROM ingestion_jobs
            WHERE document_id = ? AND owner_id = ?
            """,
            (document["id"], "owner-1"),
        )

        remaining_jobs = db.execute(
            """
            SELECT COUNT(*)
            FROM ingestion_jobs
            WHERE document_id = ? AND owner_id = ?
            """,
            (document["id"], "owner-1"),
        ).fetchone()[0]

        assert remaining_jobs == 0

        db.execute(
            """
            INSERT INTO datasets (
                id, owner_id, document_id, name, source_type,
                created_at, updated_at, source_filename
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "dataset-1",
                "owner-1",
                document["id"],
                "Dataset",
                "txt",
                now,
                now,
                "source.txt",
            ),
        )

        db.execute(
            """
            INSERT INTO analysis_runs (
                id, owner_id, dataset_id, analysis_type, model_name,
                status, result_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "run-1",
                "owner-1",
                "dataset-1",
                "summary",
                "test-model",
                "completed",
                "{}",
                now,
            ),
        )

        db.execute(
            """
            INSERT INTO chunks (
                id, owner_id, document_id, chunk_index, content,
                metadata_json, token_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "chunk-1",
                "owner-1",
                document["id"],
                0,
                "chunk text",
                "{}",
                2,
                now,
            ),
        )

        db.execute(
            """
            INSERT INTO ingestion_jobs (
                id, owner_id, document_id, job_type, status, attempt,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "job-1",
                "owner-1",
                document["id"],
                "ingest",
                "succeeded",
                1,
                now,
                now,
            ),
        )

    index_store = SQLiteIndexStore(tmp_path / "index.db")

    index_store.generations.create_generation(
        "generation-1",
        "generation-create-op-1",
        {"provider": "test", "model": "test-model", "dimension": 2},
    )

    index_store.generations.create_generation(
        "generation-2",
        "generation-create-op-2",
        {"provider": "test", "model": "test-model", "dimension": 2},
    )

    with sqlite3.connect(tmp_path / "index.db") as db:
        db.execute(
            """
            INSERT INTO indexed_chunks (
                generation_id, chunk_id, document_id, chunk_index,
                vector_json, model, dimension, metadata_json, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "generation-1",
                "chunk-1",
                document["id"],
                0,
                "[1, 0]",
                "test-model",
                2,
                "{}",
                now,
            ),
        )

        db.execute(
            """
            INSERT INTO indexed_chunks (
                generation_id, chunk_id, document_id, chunk_index,
                vector_json, model, dimension, metadata_json, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "generation-2",
                "chunk-1",
                document["id"],
                0,
                "[0, 1]",
                "test-model",
                2,
                "{}",
                now,
            ),
        )

    operations = DeletionOperationRepository()
    chunks = ChunkRepository()
    jobs = IngestionJobRepository()

    purge = PurgeService(
        operations=operations,
        documents=documents,
        chunks=chunks,
        jobs=jobs,
        index_store=index_store,
        source_storage=source_storage,
        archive_storage=archive_storage,
    )

    deletion = DeletionService(
        documents=documents,
        locks=DocumentLockRepository(),
        operations=operations,
        purge=purge,
    )

    return {
        "tmp_path": tmp_path,
        "document": document,
        "documents": documents,
        "source_storage": source_storage,
        "archive_storage": archive_storage,
        "index_store": index_store,
        "operations": operations,
        "chunks": chunks,
        "jobs": jobs,
        "purge": purge,
        "deletion": deletion,
    }


def test_deletion_archives_verifies_and_purges_all_layers(deletion_setup):
    ctx = deletion_setup
    document = ctx["document"]

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    result = ctx["deletion"].confirm_and_execute(
        document["id"],
        "owner-1",
        confirmation["lock_token"],
    )

    assert result["status"] == "completed"
    assert result["purged_vectors"] == 2
    assert result["purged_chunks"] == 1
    assert result["purged_jobs"] == 1
    assert result["purged_file"] is True

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is None

    assert ctx["index_store"].count("generation-1") == 0
    assert ctx["index_store"].count("generation-2") == 0

    assert (
        ctx["archive_storage"].verify(document["id"])["sha256"]
        == result["source_sha256"]
    )

    with get_db() as db:
        dataset = db.execute(
            """
            SELECT source_sha256, source_purged_at
            FROM datasets
            WHERE id = ?
            """,
            ("dataset-1",),
        ).fetchone()

        assert dataset["source_sha256"] == result["source_sha256"]
        assert dataset["source_purged_at"] is not None

        assert db.execute(
            "SELECT COUNT(*) FROM analysis_runs WHERE id = 'run-1'"
        ).fetchone()[0] == 1

        assert db.execute(
            "SELECT COUNT(*) FROM chunks"
        ).fetchone()[0] == 0

        assert db.execute(
            "SELECT COUNT(*) FROM ingestion_jobs"
        ).fetchone()[0] == 0

        assert db.execute(
            "SELECT COUNT(*) FROM user_document_gates"
        ).fetchone()[0] == 0


def test_archive_verification_failure_retains_source_and_active_data(
    deletion_setup,
    monkeypatch,
):
    ctx = deletion_setup
    document = ctx["document"]

    original_archive = ctx["archive_storage"].archive

    def corrupt_after_archive(*args, **kwargs):
        manifest = original_archive(*args, **kwargs)

        ctx["archive_storage"]._path(
            manifest["archive_key"]
        ).write_bytes(b"corrupted archive bytes")

        return manifest

    monkeypatch.setattr(
        ctx["archive_storage"],
        "archive",
        corrupt_after_archive,
    )

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    with pytest.raises(Exception):
        ctx["deletion"].confirm_and_execute(
            document["id"],
            "owner-1",
            confirmation["lock_token"],
        )

    assert ctx["source_storage"].get_path(
        document["storage_key"]
    ).is_file()

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is not None

    assert ctx["index_store"].count("generation-1") == 1
    assert ctx["index_store"].count("generation-2") == 1

    assert len(
        ctx["chunks"].get_by_document(
            document["id"], "owner-1"
        )
    ) == 1

    operation = ctx["operations"].list_by_owner("owner-1")[0]

    assert operation["status"] == "failed"

    assert ctx["operations"].get_gate(
        "owner-1", operation["id"]
    )["state"] == "fenced"


def test_partial_purge_can_be_retried_idempotently(
    deletion_setup,
    monkeypatch,
):
    ctx = deletion_setup
    document = ctx["document"]

    original_delete = ctx["chunks"].delete_by_document
    calls = {"count": 0}

    def fail_once(*args, **kwargs):
        calls["count"] += 1

        if calls["count"] == 1:
            raise RuntimeError(
                "simulated backend chunk purge failure"
            )

        return original_delete(*args, **kwargs)

    monkeypatch.setattr(
        ctx["chunks"],
        "delete_by_document",
        fail_once,
    )

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    with pytest.raises(Exception):
        ctx["deletion"].confirm_and_execute(
            document["id"],
            "owner-1",
            confirmation["lock_token"],
        )

    # Vectors committed before the failure; retry safely sees zero vectors.
    assert ctx["index_store"].count("generation-1") == 0
    assert ctx["index_store"].count("generation-2") == 0

    assert ctx["source_storage"].get_path(
        document["storage_key"]
    ).is_file()

    operation = ctx["operations"].list_by_owner("owner-1")[0]

    result = ctx["deletion"].retry(
        operation["id"], "owner-1"
    )

    assert result["status"] == "completed"

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is None

    assert ctx["index_store"].count("generation-1") == 0
    assert ctx["index_store"].count("generation-2") == 0
    assert calls["count"] == 2


def test_confirmation_is_owner_scoped_and_cancel_only_releases_confirmation_lock(
    deletion_setup,
):
    ctx = deletion_setup
    document = ctx["document"]

    with pytest.raises(Exception):
        ctx["deletion"].request_confirmation(
            document["id"], "other-owner"
        )

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    cancelled = ctx["deletion"].cancel_confirmation(
        document["id"],
        "owner-1",
        confirmation["lock_token"],
    )

    assert cancelled["released"] is True


def test_owner_gate_drains_admitted_jobs_before_retrying_purge(
    deletion_setup,
):
    ctx = deletion_setup
    document = ctx["document"]
    now = "2026-12-16T10:00:00+00:00"

    with get_db() as db:
        db.execute(
            """
            UPDATE ingestion_jobs
            SET status = 'queued'
            WHERE id = 'job-1'
            """
        )
    admit_to_batch("job-1")

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    pending = ctx["deletion"].confirm_and_execute(
        document["id"],
        "owner-1",
        confirmation["lock_token"],
    )

    assert pending["status"] == "pending"

    operation_id = pending["operation_id"]

    claimed = ctx["jobs"].claim_next_job(
        owner_id="owner-1",
        now=now,
    )

    assert claimed.status.value == "updated"
    claim = claimed.data

    succeeded = ctx["jobs"].finalize_ingestion_claim(
        job_id=claim["id"],
        owner_id=claim["owner_id"],
        document_id=claim["document_id"],
        claim_generation=claim["claim_generation"],
        claim_id=claim["claim_id"],
        now=now,
    )

    assert succeeded.status.value == "updated"
    assert succeeded.data["status"] == "succeeded"

    assert ctx["operations"].get_gate(
        "owner-1", operation_id
    )["state"] == "fenced"

    assert ctx["operations"].get_gate(
        "owner-1", operation_id
    )["state"] == "fenced"

    result = ctx["deletion"].retry(
        operation_id, "owner-1"
    )

    assert result["status"] == "completed"

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is None


def test_retry_recovers_when_source_was_deleted_before_metadata_commit(
    deletion_setup,
    monkeypatch,
):
    ctx = deletion_setup
    document = ctx["document"]

    original_complete = ctx["operations"].complete_and_release
    calls = {"count": 0}

    def fail_once(**kwargs):
        calls["count"] += 1

        if calls["count"] == 1:
            raise RuntimeError(
                "simulated final DB commit failure"
            )

        return original_complete(**kwargs)

    monkeypatch.setattr(
        ctx["operations"],
        "complete_and_release",
        fail_once,
    )

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    with pytest.raises(Exception):
        ctx["deletion"].confirm_and_execute(
            document["id"],
            "owner-1",
            confirmation["lock_token"],
        )

    assert not ctx["source_storage"].get_path(
        document["storage_key"]
    ).exists()

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is not None

    operation = ctx["operations"].list_by_owner("owner-1")[0]

    result = ctx["deletion"].retry(
        operation["id"], "owner-1"
    )

    assert result["status"] == "completed"

    assert ctx["documents"].get_by_id(
        document["id"], "owner-1"
    ) is None

    assert calls["count"] == 2


def test_cancel_endpoint_cannot_release_promoted_execution_lock(
    deletion_setup,
):
    ctx = deletion_setup
    document = ctx["document"]

    confirmation = ctx["deletion"].request_confirmation(
        document["id"], "owner-1"
    )

    operation_id = "operation-execution-lock-test"

    promoted = ctx["operations"].create_and_promote_lock(
        operation_id=operation_id,
        document_id=document["id"],
        owner_id="owner-1",
        lock_token=confirmation["lock_token"],
        now=datetime.now(timezone.utc).isoformat(),
    )

    assert promoted is not None

    cancelled = ctx["deletion"].cancel_confirmation(
        document["id"],
        "owner-1",
        confirmation["lock_token"],
    )

    assert cancelled["released"] is False

    lock = DocumentLockRepository().get_active_lock(
        document["id"],
        "owner-1",
        "2026-12-16T10:01:00+00:00",
    )

    assert lock["purpose"] == "execution"
    assert lock["operation_id"] == operation_id
