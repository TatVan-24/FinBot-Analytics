import pytest

import core.database as database
from core.database import init_db
from core.exceptions import AppException
from repositories.document_repository import DocumentRepository
from services.documents.service import DocumentService
from storage.local_file_storage import LocalFileStorage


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

    return DocumentService(
        repository=repository,
        storage=storage,
    )


def test_upload_document_persists_metadata_and_file(service):
    content = b"Financial report content"

    document = service.upload_document(
        owner_id="user-1",
        filename="report.pdf",
        content=content,
        content_type="application/pdf",
    )

    assert document["filename"] == "report.pdf"
    assert document["owner_id"] == "user-1"
    assert document["size_bytes"] == len(content)
    assert document["status"] == "uploaded"

    stored_content = service.storage.read(document["storage_key"])
    assert stored_content == content

    saved_document = service.get_document(
        document["id"],
        "user-1",
    )
    assert saved_document["id"] == document["id"]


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
            filename="empty.pdf",
            content=b"",
        )

    assert exc.value.status_code == 422


def test_upload_rejects_file_over_10mb(service):
    with pytest.raises(AppException) as exc:
        service.upload_document(
            owner_id="user-1",
            filename="large.pdf",
            content=b"x" * (10 * 1024 * 1024 + 1),
        )

    assert exc.value.status_code == 413


def test_delete_document_removes_metadata_and_file(service):
    document = service.upload_document(
        owner_id="user-1",
        filename="report.txt",
        content=b"Test content",
    )

    storage_key = document["storage_key"]

    result = service.delete_document(
        document["id"],
        "user-1",
    )

    assert result == {
        "id": document["id"],
        "deleted": True,
    }

    assert service.repository.get_by_id(
        document["id"],
        "user-1",
    ) is None

    assert not service.storage.get_path(storage_key).exists()


def test_user_cannot_delete_another_users_document(service):
    document = service.upload_document(
        owner_id="user-1",
        filename="private.pdf",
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