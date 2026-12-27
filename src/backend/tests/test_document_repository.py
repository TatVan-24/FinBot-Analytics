
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from core.database import init_db
from repositories.document_repository import DocumentRepository


@pytest.fixture
def repository(tmp_path, monkeypatch):
    # Keep this fixture explicitly isolated even without relying only on the
    # suite-wide safety fixture in conftest.py.
    import core.database as backend_database

    monkeypatch.setattr(backend_database, "DATABASE_PATH", tmp_path / "app.db")
    init_db()
    return DocumentRepository()


@pytest.fixture
def sample_document():
    now = datetime.now(timezone.utc).isoformat()

    return {
        "id": str(uuid4()),
        "owner_id": "test-user",
        "filename": "financial_report.pdf",
        "file_extension": "pdf",
        "content_type": "application/pdf",
        "size_bytes": 1024,
        "storage_key": f"uploads/{uuid4()}.pdf",
        "status": "uploaded",
        "created_at": now,
        "updated_at": now,
    }


def test_create_document(repository, sample_document):
    result = repository.create(sample_document)

    assert result["id"] == sample_document["id"]
    assert result["filename"] == "financial_report.pdf"
    assert result["owner_id"] == "test-user"


def test_get_document(repository, sample_document):
    repository.create(sample_document)

    result = repository.get_by_id(
        sample_document["id"],
        "test-user",
    )

    assert result is not None
    assert result["filename"] == "financial_report.pdf"


def test_get_document_wrong_owner(repository, sample_document):
    repository.create(sample_document)

    result = repository.get_by_id(
        sample_document["id"],
        "another-user",
    )

    assert result is None


def test_list_documents(repository, sample_document):
    repository.create(sample_document)

    result = repository.list("test-user")

    assert len(result) >= 1
    assert any(
        item["id"] == sample_document["id"]
        for item in result
    )


def test_filter_documents_by_extension(repository, sample_document):
    repository.create(sample_document)

    result = repository.list(
        owner_id="test-user",
        file_extension="pdf",
    )

    assert any(
        item["id"] == sample_document["id"]
        for item in result
    )


def test_delete_document(repository, sample_document):
    repository.create(sample_document)

    deleted = repository.delete(
        sample_document["id"],
        "test-user",
    )

    assert deleted is True

    result = repository.get_by_id(
        sample_document["id"],
        "test-user",
    )

    assert result is None


def test_delete_document_wrong_owner(repository, sample_document):
    repository.create(sample_document)

    deleted = repository.delete(
        sample_document["id"],
        "another-user",
    )

    assert deleted is False
