
import pytest
from fastapi.testclient import TestClient

import core.database as database
from app import app
from core.database import init_db
from api.dependencies.auth import get_current_user_id
from api.routes.conversations import get_conversation_service
from services.conversations.service import ConversationService


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "test.db",
    )
    init_db()

    service = ConversationService()

    app.dependency_overrides[get_conversation_service] = lambda: service
    app.dependency_overrides[get_current_user_id] = lambda: "user-1"

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def test_create_conversation(client):
    response = client.post(
        "/api/v1/conversations",
        json={"title": "Financial research"},
    )

    assert response.status_code == 201

    data = response.json()
    assert data["title"] == "Financial research"
    assert data["owner_id"] == "user-1"
    assert data["id"]


def test_user_has_one_persistent_conversation(client):
    first = client.post("/api/v1/conversations", json={"title": "Research 1"})
    second = client.post("/api/v1/conversations", json={"title": "Research 2"})
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    response = client.get("/api/v1/conversations")
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert len(response.json()["items"]) == 1


def test_create_and_get_messages(client):
    conversation = client.post(
        "/api/v1/conversations",
        json={"title": "Research"},
    ).json()

    conversation_id = conversation["id"]

    create_response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={
            "role": "user",
            "content": "Analyze gold price",
        },
    )

    assert create_response.status_code == 201
    assert create_response.json()["content"] == "Analyze gold price"

    detail_response = client.get(
        f"/api/v1/conversations/{conversation_id}",
    )

    assert detail_response.status_code == 200
    messages = detail_response.json()["messages"]

    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "Analyze gold price"


def test_list_messages_with_pagination(client):
    conversation = client.post(
        "/api/v1/conversations",
        json={"title": "Research"},
    ).json()

    conversation_id = conversation["id"]

    for index in range(3):
        response = client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={
                "role": "user",
                "content": f"Message {index}",
            },
        )
        assert response.status_code == 201

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        params={"limit": 2, "offset": 0},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 3
    assert data["limit"] == 2
    assert len(data["items"]) == 2


def test_conversation_cannot_be_deleted(client):
    conversation = client.post(
        "/api/v1/conversations", json={"title": "Research"}
    ).json()
    response = client.delete(f"/api/v1/conversations/{conversation['id']}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONVERSATION_PERSISTENT"


def test_reset_context_preserves_messages_and_opens_new_segment(client):
    current = client.get("/api/v1/conversations/current").json()
    conversation_id = current["id"]
    first_segment = current["active_context"]["id"]

    created = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"role": "user", "content": "Analyze gold market"},
    )
    assert created.status_code == 201
    assert created.json()["segment_id"] == first_segment

    reset = client.post("/api/v1/conversations/current/reset-context")
    assert reset.status_code == 200
    data = reset.json()
    assert data["id"] == conversation_id
    assert data["active_context"]["id"] != first_segment
    assert "Analyze gold market" in data["active_context"]["carryover_summary"]
    assert len(data["messages"]) == 1
    assert data["messages"][0]["segment_id"] == first_segment


def test_user_cannot_access_another_users_conversation(
    client,
):
    conversation = client.post(
        "/api/v1/conversations",
        json={"title": "Private research"},
    ).json()

    conversation_id = conversation["id"]

    app.dependency_overrides[get_current_user_id] = lambda: "user-2"

    response = client.get(
        f"/api/v1/conversations/{conversation_id}",
    )

    assert response.status_code == 404
