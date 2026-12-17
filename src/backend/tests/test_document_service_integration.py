import sqlite3

import pytest

import core.database as database
from core.database import init_db
from core.exceptions import AppException
from repositories.document_repository import DocumentRepository
from services.documents.service import DocumentService
from storage.local_file_storage import LocalFileStorage

from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.document_ingestion_repository import DocumentIngestionRepository
from core.database import get_db



@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "test.db",
    )

    init_db()

    repository = DocumentRepository()
    storage = LocalFileStorage(tmp_path / "uploads")
    ingestion_repository = DocumentIngestionRepository()

    return DocumentService(
        repository=repository,
        storage=storage,
        ingestion_repository=ingestion_repository,
    )



def test_upload_document_persists_metadata_file_and_job(service):
    content = b"Financial report content"

    document = service.upload_document(
        owner_id="user-1",
        filename="report.txt",
        content=content,
        content_type="text/plain",
    )

    assert document["filename"] == "report.txt"
    assert document["owner_id"] == "user-1"
    assert document["size_bytes"] == len(content)
    assert document["status"] == "uploaded"

    stored_content = service.storage.read(document["storage_key"])
    assert stored_content == content

    saved_document = service.get_document(document["id"], "user-1")
    assert saved_document["id"] == document["id"]

    jobs = IngestionJobRepository().list(
        owner_id="user-1",
        document_id=document["id"],
    )
    assert len(jobs) == 1
    assert jobs[0]["status"] == "queued"
    assert jobs[0]["job_type"] == "KNOWLEDGE_INDEXING"

def test_upload_rejects_unsupported_file(service):
    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="malware.exe",
            content=b"test",
        )

    assert exc.value.status_code == 422


def test_upload_rejects_empty_file(service):
    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="empty.txt",
            content=b"",
        )

    assert exc.value.status_code == 422


def test_upload_rejects_file_over_10mb(service):
    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="large.txt",
            content=b"x" * (10 * 1024 * 1024 + 1),
        )

    assert exc.value.status_code == 413


def test_direct_delete_requires_confirmation_and_preserves_data(service):
    document = service.upload_document(
        owner_id="user-1",
        filename="report.txt",
        content=b"Test content",
    )

    storage_key = document["storage_key"]

    with pytest.raises(AppException) as exc:
        service.delete_document(document["id"], "user-1")

    assert exc.value.status_code == 409

    assert service.repository.get_by_id(
        document["id"],
        "user-1",
    ) is not None

    assert service.storage.get_path(storage_key).is_file()


def test_user_cannot_delete_another_users_document(service):
    document = service.upload_document(
        owner_id="user-1",
        filename="private.txt",
        content=b"Private content",
    )

    with pytest.raises(AppException) as exc:
        service.delete_document(
            document["id"],
            "user-2",
        )

    assert exc.value.status_code == 404

    # Original owner's metadata and file must remain.
    assert service.get_document(
        document["id"],
        "user-1",
    ) is not None

    assert service.storage.get_path(
        document["storage_key"]
    ).is_file()


@pytest.mark.parametrize("filename", ["report.csv", "report.pdf"])
def test_upload_rejects_formats_without_pipeline(service, filename):
    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename=filename,
            content=b"test content",
        )

    assert exc.value.status_code == 422
    assert exc.value.code == "UNSUPPORTED_FILE_TYPE"


def test_upload_rejected_by_user_gate_creates_no_document_or_job(
    service,
):
    with get_db() as db:
        db.execute(
            """
            INSERT INTO user_document_gates (
                owner_id, operation_id, state, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "user-1",
                "deletion-operation-1",
                "draining",
                "2026-12-16T00:00:00+00:00",
                "2026-12-16T00:00:00+00:00",
            ),
        )

    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="report.txt",
            content=b"Financial report",
        )

    assert exc.value.status_code == 409
    assert exc.value.code == "USER_DOCUMENTS_LOCKED"

    assert service.repository.list("user-1") == []
    assert IngestionJobRepository().list("user-1") == []
    assert list(service.storage.root_dir.iterdir()) == []


def test_document_and_job_creation_roll_back_together_on_job_insert_failure(
    service,
):
    now = "2026-12-16T00:00:00+00:00"
    document_id = "document-rollback-test"
    duplicate_job_id = "duplicate-job-id"

    existing_document = {
        "id": "existing-document",
        "owner_id": "user-1",
        "filename": "existing.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": 4,
        "storage_key": "existing.txt",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }
    service.repository.create(existing_document)

    existing_job = {
        "id": duplicate_job_id,
        "owner_id": "user-1",
        "document_id": existing_document["id"],
        "job_type": "KNOWLEDGE_INDEXING",
        "status": "queued",
        "attempt": 0,
        "error_message": None,
        "started_at": None,
        "completed_at": None,
        "created_at": now,
        "updated_at": now,
        "admitted_operation_id": None,
    }
    IngestionJobRepository().create(existing_job, now=now)

    document = {
        "id": document_id,
        "owner_id": "user-1",
        "filename": "new.txt",
        "file_extension": "txt",
        "content_type": "text/plain",
        "size_bytes": 3,
        "storage_key": "new.txt",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }
    job = {
        **existing_job,
        "document_id": document_id,
        "admitted_operation_id": None,
        "created_at": now,
        "updated_at": now,
    }

    with pytest.raises(sqlite3.IntegrityError):
        DocumentIngestionRepository().create_document_and_job(
            document=document,
            job=job,
            now=now,
        )

    assert service.repository.get_by_id(document_id, "user-1") is None

    jobs = IngestionJobRepository().list("user-1")
    assert len(jobs) == 1
    assert jobs[0]["id"] == duplicate_job_id
