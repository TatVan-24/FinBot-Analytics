import pytest
from fastapi.testclient import TestClient

import core.database as database
from app import app
from core.database import init_db
from api.routes.documents import get_document_service
from repositories.document_repository import DocumentRepository
from services.documents.service import DocumentService
from storage.local_file_storage import LocalFileStorage


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    init_db()

    service = DocumentService(
        repository=DocumentRepository(),
        storage=LocalFileStorage(tmp_path / "uploads"),
    )

    app.dependency_overrides[get_document_service] = lambda: service

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def test_upload_document(client):
    response = client.post(
        "/api/v1/documents",
        files={"file": ("report.txt", b"Financial report", "text/plain")},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["filename"] == "report.txt"
    assert data["file_extension"] == "txt"
    assert data["size_bytes"] == len(b"Financial report")
    assert "storage_key" not in data
    assert "owner_id" not in data


def test_list_documents(client):
    client.post(
        "/api/v1/documents",
        files={"file": ("report.txt", b"Report", "text/plain")},
    )

    response = client.get("/api/v1/documents")

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1


def test_get_document(client):
    upload = client.post(
        "/api/v1/documents",
        files={"file": ("report.txt", b"Report", "text/plain")},
    )
    document_id = upload.json()["id"]

    response = client.get(f"/api/v1/documents/{document_id}")

    assert response.status_code == 200
    assert response.json()["id"] == document_id


def test_delete_document_requires_valid_confirmation(client):
    upload = client.post(
        "/api/v1/documents",
        files={"file": ("report.txt", b"Report", "text/plain")},
    )
    document_id = upload.json()["id"]

    confirmation = client.post(
        f"/api/v1/documents/{document_id}/deletion-confirmation"
    )

    assert confirmation.status_code == 200
    lock_token = confirmation.json()["lock_token"]

    response = client.request(
        "DELETE",
        f"/api/v1/documents/{document_id}",
        json={"lock_token": "invalid-token"},
    )

    assert response.status_code == 409

    # Invalid token must not remove the document.
    listing = client.get("/api/v1/documents")
    assert listing.json()["total"] == 1

    cancelled = client.request(
        "DELETE",
        f"/api/v1/documents/{document_id}/deletion-confirmation",
        json={"lock_token": lock_token},
    )

    assert cancelled.status_code == 200
    assert cancelled.json()["released"] is True


def test_get_nonexistent_document(client):
    response = client.get("/api/v1/documents/nonexistent-id")

    assert response.status_code == 404


def test_upload_unsupported_file(client):
    response = client.post(
        "/api/v1/documents",
        files={"file": ("malware.exe", b"test", "application/octet-stream")},
    )

    assert response.status_code == 422

@pytest.mark.parametrize(
    "filename,content_type",
    [
        ("report.csv", "text/csv"),
        ("report.pdf", "application/pdf"),
    ],
)
def test_upload_formats_without_pipeline_are_rejected(
    client,
    filename,
    content_type,
):
    response = client.post(
        "/api/v1/documents",
        files={"file": (filename, b"test content", content_type)},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNSUPPORTED_FILE_TYPE"