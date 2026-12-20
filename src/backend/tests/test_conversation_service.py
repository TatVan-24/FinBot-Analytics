
import json
from unittest.mock import Mock

import pytest

from core.exceptions import AppException
import core.database as database
from core.database import init_db, get_db
from services.conversations.service import ConversationService
from repositories.message_repository import (
    MessageWriteResult,
    MessageWriteStatus,
)

@pytest.fixture
def conversation_repository():
    return Mock()


@pytest.fixture
def message_repository():
    return Mock()


@pytest.fixture
def service(
    conversation_repository,
    message_repository,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        database,
        "DATABASE_PATH",
        tmp_path / "service-test.db",
    )
    init_db()

    with get_db() as db:
        db.execute(
            "INSERT INTO conversations "
            "(id, owner_id, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "conv-1",
                "user-1",
                "Research",
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        db.execute(
            "INSERT INTO context_segments "
            "(id, conversation_id, sequence_number, title, status, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                "segment-1",
                "conv-1",
                1,
                "Initial context",
                "active",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    return ConversationService(
        conversation_repository=conversation_repository,
        message_repository=message_repository,
    )


@pytest.fixture
def service(
    conversation_repository,
    message_repository,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "service-test.db")
    init_db()
    with get_db() as db:
        db.execute(
            "INSERT INTO conversations (id, owner_id, title, created_at, updated_at) "
            "VALUES ('conv-1', 'user-1', 'Research', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        db.execute(
            "INSERT INTO context_segments (id, conversation_id, sequence_number, title, status, started_at) "
            "VALUES ('segment-1', 'conv-1', 1, 'Initial context', 'active', '2026-01-01T00:00:00+00:00')"
        )
    return ConversationService(
        conversation_repository=conversation_repository,
        message_repository=message_repository,
    )


def test_create_conversation_returns_existing_single_conversation(service, conversation_repository):
    conversation_repository.get_by_owner.return_value = {
        "id": "conv-1", "owner_id": "user-1", "title": "Research"
    }
    result = service.create_conversation("user-1", "Financial research")

    assert result["owner_id"] == "user-1"
    assert result["title"] == "Research"
    conversation_repository.create.assert_not_called()


def test_list_conversations_returns_only_the_persistent_conversation(service, conversation_repository):
    expected = {"id": "conv-1", "owner_id": "user-1", "title": "Research"}
    conversation_repository.get_by_owner.return_value = expected
    assert service.list_conversations("user-1") == [expected]


def test_get_conversation_with_messages(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
        "title": "Research",
    }
    message_repository.list_by_conversation.return_value = [
        {
            "id": "msg-1",
            "conversation_id": "conv-1",
            "role": "user",
            "content": "Analyze gold",
            "attachments": '["doc-1"]',
            "metadata": "{}",
        }
    ]

    result = service.get_conversation("conv-1", "user-1")

    assert result["id"] == "conv-1"
    assert len(result["messages"]) == 1
    assert result["messages"][0]["attachments"] == ["doc-1"]
    assert result["messages"][0]["metadata"] == {}


def test_get_conversation_not_found(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = None

    with pytest.raises(AppException) as exc:
        service.get_conversation("missing", "user-1")

    assert exc.value.status_code == 404


def test_delete_conversation_is_rejected(service, conversation_repository):
    conversation_repository.get_by_id.return_value = {"id": "conv-1", "owner_id": "user-1"}
    with pytest.raises(AppException) as exc:
        service.delete_conversation("conv-1", "user-1")
    assert exc.value.status_code == 409
    assert exc.value.code == "CONVERSATION_PERSISTENT"


def test_create_message_success(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    def create_result(**kwargs):
        message = kwargs["message"]
        return MessageWriteResult(
            status=MessageWriteStatus.CREATED,
            message={
                **message,
                "segment_id": "segment-1",
            },
        )

    message_repository.create_in_active_segment.side_effect = create_result

    result = service.create_message(
        conversation_id="conv-1",
        owner_id="user-1",
        role="user",
        content="Analyze this report",
        attachments=["doc-1"],
    )

    assert result["role"] == "user"
    assert result["content"] == "Analyze this report"
    assert result["attachments"] == ["doc-1"]
    assert result["metadata"] == {}
    assert result["segment_id"] == "segment-1"

    message_repository.create_in_active_segment.assert_called_once()

    kwargs = message_repository.create_in_active_segment.call_args.kwargs
    assert kwargs["owner_id"] == "user-1"
    assert kwargs["attachment_document_ids"] == ["doc-1"]
    assert kwargs["message"]["conversation_id"] == "conv-1"
    assert kwargs["now"] == kwargs["message"]["created_at"]


def test_create_message_rejects_invalid_role(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "invalid",
            "Hello",
        )

    assert exc.value.status_code == 422
    assert exc.value.code == "INVALID_MESSAGE_ROLE"


def test_create_message_rejects_empty_content(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "   ",
        )

    assert exc.value.status_code == 422


def test_create_message_rejects_invalid_attachment_type(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "Hello",
            attachments={"doc-1"},
        )

    assert exc.value.status_code == 422


def test_create_message_rejects_unhashable_attachment(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "Hello",
            attachments=[{"id": "doc-1"}],
        )

    assert exc.value.status_code == 422
    assert exc.value.code == "INVALID_DOCUMENT_ID"


def test_create_message_rejects_duplicate_attachments(
    service,
    conversation_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "Hello",
            attachments=["doc-1", "doc-1"],
        )

    assert exc.value.status_code == 422
    assert exc.value.code == "DUPLICATE_MESSAGE_ATTACHMENTS"


def test_create_message_rejects_document_not_found(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    message_repository.create_in_active_segment.return_value = (
        MessageWriteResult(
            status=MessageWriteStatus.DOCUMENT_NOT_FOUND,
        )
    )

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "Hello",
            attachments=["missing-doc"],
        )

    assert exc.value.status_code == 404
    assert exc.value.code == "DOCUMENT_NOT_FOUND"

def test_create_message_rejects_locked_document(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }

    message_repository.create_in_active_segment.return_value = (
        MessageWriteResult(
            status=MessageWriteStatus.DOCUMENT_LOCKED,
        )
    )

    with pytest.raises(AppException) as exc:
        service.create_message(
            "conv-1",
            "user-1",
            "user",
            "Analyze this document",
            attachments=["doc-1"],
        )

    assert exc.value.status_code == 409
    assert exc.value.code == "DOCUMENT_LOCKED"

def test_list_messages(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }
    message_repository.list_by_conversation.return_value = [
        {
            "id": "msg-1",
            "conversation_id": "conv-1",
            "role": "user",
            "content": "Hello",
            "attachments": "[]",
            "created_at": "2026-12-04T10:00:00+00:00",
            "metadata": json.dumps({}),
        }
    ]
    message_repository.count_by_conversation.return_value = 1

    result = service.list_messages(
        "conv-1",
        "user-1",
        limit=10,
        offset=0,
    )

    assert result["total"] == 1
    assert len(result["items"]) == 1
    assert result["limit"] == 10


def test_get_processing_gate_returns_repository_status(
    service,
    message_repository,
):
    expected = {
        "is_locked": True,
        "active_job_count": 2,
    }
    message_repository.get_processing_gate_status.return_value = expected

    result = service.get_processing_gate("user-1")

    assert result == expected
    message_repository.get_processing_gate_status.assert_called_once_with(
        "user-1"
    )


def test_create_message_rejects_closed_processing_gate(
    service,
    conversation_repository,
    message_repository,
):
    conversation_repository.get_by_id.return_value = {
        "id": "conv-1",
        "owner_id": "user-1",
    }
    message_repository.create_in_active_segment.return_value = (
        MessageWriteResult(
            status=MessageWriteStatus.PROCESSING_GATE_CLOSED,
        )
    )

    with pytest.raises(AppException) as exc:
        service.create_message(
            conversation_id="conv-1",
            owner_id="user-1",
            role="user",
            content="Hello",
        )

    assert exc.value.status_code == 409
    assert exc.value.code == "PROCESSING_GATE_CLOSED"
