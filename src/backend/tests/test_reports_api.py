import pytest
from fastapi.testclient import TestClient

import core.database as database
from app import app
from core.database import init_db
from api.routes.reports import get_artifact_service
from services.artifacts.service import ArtifactService

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    init_db()

    service = ArtifactService()
    app.dependency_overrides[get_artifact_service] = lambda: service

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def create_report(client, title="Gold Market Analysis"):
    return client.post(
        "/api/v1/reports",
        json={
            "title": title,
            "category": "Market Research",
            "status": "completed",
            "summary": "Gold market overview",
            "html": "<html><body>Report</body></html>",
        },
    )


def test_create_report(client):
    response = create_report(client)

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Gold Market Analysis"
    assert data["category"] == "Market Research"
    assert data["status"] == "completed"
    assert "owner_id" not in data


def test_list_reports(client):
    create_report(client)

    response = client.get("/api/v1/reports")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1


def test_list_reports_with_filters(client):
    create_report(client, "Gold Market Analysis")
    client.post(
        "/api/v1/reports",
        json={
            "title": "Apple Research",
            "category": "Company Research",
            "status": "draft",
        },
    )

    response = client.get(
        "/api/v1/reports",
        params={
            "search": "Gold",
            "category": "Market Research",
            "status": "completed",
        },
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["title"] == "Gold Market Analysis"


def test_get_report(client):
    created = create_report(client).json()

    response = client.get(f"/api/v1/reports/{created['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_delete_report(client):
    created = create_report(client).json()

    response = client.delete(f"/api/v1/reports/{created['id']}")

    assert response.status_code == 200
    assert response.json() == {
        "id": created["id"],
        "deleted": True,
    }
    assert client.get("/api/v1/reports").json()["total"] == 0


def test_get_nonexistent_report(client):
    response = client.get("/api/v1/reports/nonexistent-id")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {
            "title": "Invalid Status",
            "category": "Market Research",
            "status": "unknown",
        },
        {
            "title": "   ",
            "category": "Market Research",
        },
    ],
)
def test_create_report_rejects_invalid_data(client, payload):
    response = client.post("/api/v1/reports", json=payload)

    assert response.status_code == 422


def test_create_note(client):
    response = client.post(
        "/api/v1/reports",
        json={
            "title": "Deep Learning Fundamentals",
            "category": "Company Research",
            "type": "NOTE",
            "summary": "Learning notes",
            "html": "<html><body>Deep Learning</body></html>",
        },
    )

    assert response.status_code == 201
    data = response.json()

    assert data["type"] == "NOTE"
    assert data["title"] == "Deep Learning Fundamentals"


def test_filter_reports_by_type(client):
    create_report(client)

    client.post(
        "/api/v1/reports",
        json={
            "title": "Deep Learning Notes",
            "category": "Company Research",
            "type": "NOTE",
        },
    )

    response = client.get(
        "/api/v1/reports",
        params={"type": "NOTE"},
    )

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 1
    assert data["items"][0]["type"] == "NOTE"

def test_create_report_accepts_dynamic_category(client):
    response = client.post(
        "/api/v1/reports",
        json={
            "title": "Custom Category",
            "category": "Unknown Category",
        },
    )

    assert response.status_code == 201
    assert response.json()["category"] == "Unknown Category"

def test_list_report_categories(client):
    create_report(client, "Gold Market Analysis")

    client.post(
        "/api/v1/reports",
        json={
            "title": "Apple Research",
            "category": "Company Research",
            "type": "NOTE",
        },
    )

    response = client.get("/api/v1/reports/categories")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            "Company Research",
            "Market Research",
        ]
    }


def test_list_report_categories_empty(client):
    response = client.get("/api/v1/reports/categories")

    assert response.status_code == 200
    assert response.json() == {"items": []}