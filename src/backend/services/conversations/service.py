
import json
from datetime import datetime, timezone
from uuid import uuid4

from core.exceptions import AppException
# from repositories.conversation_repository import ConversationRepository
# from repositories.message_repository import MessageRepository
from repositories.message_repository import (
    MessageRepository,
    MessageWriteStatus,
)
from repositories.conversation_repository import ConversationRepository

from repositories.document_repository import DocumentRepository
from core.database import get_db


MESSAGE_ROLES = {"user", "assistant", "system"}

class ConversationService:
    def __init__(
        self,
        conversation_repository=None,
        message_repository=None,
        retrieval_runs=None,
    ):
        self.retrieval_runs = retrieval_runs
        self.conversation_repository = (
            conversation_repository or ConversationRepository()
        )
        self.message_repository = (
            message_repository or MessageRepository()   
        )

    def get_processing_gate(self, owner_id):
        return self.message_repository.get_processing_gate_status(owner_id)
    
    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _serialize_message(message):
        return {
            **message,
            "attachments": json.loads(message["attachments"]),
            "metadata": json.loads(message["metadata"]),
        }

    def _ensure_active_segment(self, conversation):
        now = self._now()
        with get_db() as db:
            active = db.execute(
                "SELECT id FROM context_segments WHERE conversation_id = ? AND status = 'active'",
                (conversation["id"],),
            ).fetchone()
            if active:
                return
            latest = db.execute(
                "SELECT COALESCE(MAX(sequence_number), 0) AS sequence_number "
                "FROM context_segments WHERE conversation_id = ?",
                (conversation["id"],),
            ).fetchone()["sequence_number"]
            db.execute(
                "INSERT INTO context_segments "
                "(id, conversation_id, sequence_number, title, status, started_at) "
                "VALUES (?, ?, ?, 'New working context', 'active', ?)",
                (str(uuid4()), conversation["id"], latest + 1, now),
            )

    def create_conversation(self, owner_id, title="New conversation"):
        """Return the user's single persistent conversation, creating it once."""
        existing = self.conversation_repository.get_by_owner(owner_id)
        if existing:
            self._ensure_active_segment(existing)
            return existing

        now = self._now()
        conversation = {
            "id": str(uuid4()),
            "owner_id": owner_id,
            "title": (title.strip() if title else "Financial Research"),
            "created_at": now,
            "updated_at": now,
        }
        try:
            created = self.conversation_repository.create(conversation)
        except Exception:
            # Another request may have created the unique owner conversation.
            existing = self.conversation_repository.get_by_owner(owner_id)
            if existing:
                self._ensure_active_segment(existing)
                return existing
            raise

        segment = {
            "id": str(uuid4()),
            "conversation_id": created["id"],
            "sequence_number": 1,
            "title": "Initial context",
            "status": "active",
            "summary": "",
            "carryover_summary": "",
            "started_at": now,
            "ended_at": None,
        }
        with get_db() as db:
            db.execute(
                "INSERT OR IGNORE INTO context_segments "
                "(id, conversation_id, sequence_number, title, status, summary, "
                "carryover_summary, started_at, ended_at) "
                "VALUES (:id, :conversation_id, :sequence_number, :title, :status, "
                ":summary, :carryover_summary, :started_at, :ended_at)",
                segment,
            )
        return created

    def get_current_conversation(self, owner_id):
        conversation = self.create_conversation(owner_id)
        detail = self.get_conversation(conversation["id"], owner_id)
        with get_db() as db:
            row = db.execute(
                "SELECT * FROM context_segments WHERE conversation_id = ? "
                "AND status = 'active'",
                (conversation["id"],),
            ).fetchone()
        return {**detail, "active_context": dict(row) if row else None}

    def reset_context(self, owner_id):
        """Close the active segment and open the next one without touching history."""
        conversation = self.create_conversation(owner_id)
        now = self._now()
        with get_db() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                "SELECT * FROM context_segments WHERE conversation_id = ? "
                "AND status = 'active'",
                (conversation["id"],),
            ).fetchone()
            if active is None:
                raise AppException(409, "ACTIVE_CONTEXT_NOT_FOUND", "No active context segment exists.")

            rows = db.execute(
                "SELECT role, content FROM messages WHERE segment_id = ? "
                "ORDER BY created_at ASC, rowid ASC",
                (active["id"],),
            ).fetchall()
            # Extractive carryover: retain a compact, transparent digest of the
            # previous segment until an LLM summarizer is integrated.
            excerpts = []
            for row in rows[-8:]:
                content = " ".join((row["content"] or "").split())
                if content:
                    excerpts.append(f"{row['role'].capitalize()}: {content[:240]}")
            summary = "\n".join(excerpts)
            if len(summary) > 1800:
                summary = summary[-1800:]

            db.execute(
                "UPDATE context_segments SET status = 'closed', ended_at = ?, "
                "summary = ? WHERE id = ?",
                (now, summary, active["id"]),
            )
            sequence = active["sequence_number"] + 1
            new_segment = {
                "id": str(uuid4()),
                "conversation_id": conversation["id"],
                "sequence_number": sequence,
                "title": "New working context",
                "status": "active",
                "summary": "",
                "carryover_summary": summary,
                "started_at": now,
                "ended_at": None,
            }
            db.execute(
                "INSERT INTO context_segments "
                "(id, conversation_id, sequence_number, title, status, summary, "
                "carryover_summary, started_at, ended_at) "
                "VALUES (:id, :conversation_id, :sequence_number, :title, :status, "
                ":summary, :carryover_summary, :started_at, :ended_at)",
                new_segment,
            )
            db.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation["id"]),
            )
        return self.get_current_conversation(owner_id)

    def list_conversations(self, owner_id, limit=20, offset=0):
        conversation = self.create_conversation(owner_id)
        return [conversation] if offset == 0 and limit > 0 else []

    def get_conversation(self, conversation_id, owner_id):
        conversation = self.conversation_repository.get_by_id(
            conversation_id,
            owner_id,
        )

        if conversation is None:
            raise AppException(
                404,
                "CONVERSATION_NOT_FOUND",
                "Conversation not found.",
            )

        messages = self.message_repository.list_by_conversation(
            conversation_id,
            limit=None,
        )

        return {
            **conversation,
            "messages": [
                self._serialize_message(message)
                for message in messages
            ],
        }

    def delete_conversation(self, conversation_id, owner_id):
        conversation = self.conversation_repository.get_by_id(conversation_id, owner_id)
        if conversation is None:
            raise AppException(404, "CONVERSATION_NOT_FOUND", "Conversation not found.")
        raise AppException(
            409,
            "CONVERSATION_PERSISTENT",
            "The Analyze conversation is persistent. Use Reset Context to start a new topic.",
        )

    def create_message(
        self,
        conversation_id,
        owner_id,
        role,
        content,
        attachments=None,
        metadata=None,
    ):
        conversation = self.conversation_repository.get_by_id(
            conversation_id,
            owner_id,
        )

        if conversation is None:
            raise AppException(
                404,
                "CONVERSATION_NOT_FOUND",
                "Conversation not found.",
            )

        # Validate role
        role = role.lower() if role else ""

        if role not in MESSAGE_ROLES:
            raise AppException(
                422,
                "INVALID_MESSAGE_ROLE",
                "Message role must be user, assistant, or system.",
            )

        # Validate content
        if not isinstance(content, str) or not content.strip():
            raise AppException(
                422,
                "INVALID_MESSAGE_CONTENT",
                "Message content is required.",
            )

        # Validate attachments
        if attachments is None:
            attachments = []

        if not isinstance(attachments, list):
            raise AppException(
                422,
                "INVALID_MESSAGE_ATTACHMENTS",
                "Attachments must be a list of document IDs.",
            )

        # Validate each document ID before checking duplicates
        for document_id in attachments:
            if not isinstance(document_id, str) or not document_id.strip():
                raise AppException(
                    422,
                    "INVALID_DOCUMENT_ID",
                    "Attachment document IDs must be non-empty strings.",
                )

        # Check duplicate document IDs
        if len(attachments) != len(set(attachments)):
            raise AppException(
                422,
                "DUPLICATE_MESSAGE_ATTACHMENTS",
                "Duplicate document IDs are not allowed.",
            )

        # Validate metadata
        if metadata is None:
            metadata = {}

        if not isinstance(metadata, dict):
            raise AppException(
                422,
                "INVALID_MESSAGE_METADATA",
                "Message metadata must be a JSON object.",
            )

        # Persist message with atomic attachment and lock validation.
        now = self._now()

        message = {
            "id": str(uuid4()),
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "attachments": json.dumps(attachments),
            "created_at": now,
            "metadata": json.dumps(metadata),
        }

        result = self.message_repository.create_in_active_segment(
            message=message,
            owner_id=owner_id,
            attachment_document_ids=attachments,
            now=now,
        )

        if result.status == MessageWriteStatus.CONVERSATION_NOT_FOUND:
            raise AppException(
                404,
                "CONVERSATION_NOT_FOUND",
                "Conversation not found.",
            )

        if result.status == MessageWriteStatus.DOCUMENT_NOT_FOUND:
            raise AppException(
                404,
                "DOCUMENT_NOT_FOUND",
                "An attached document was not found.",
            )

        if result.status == MessageWriteStatus.DOCUMENT_LOCKED:
            raise AppException(
                409,
                "DOCUMENT_LOCKED",
                "An attached document is locked for deletion.",
            )

        
        if result.status == MessageWriteStatus.ACTIVE_CONTEXT_NOT_FOUND:
            raise AppException(
                409,
                "ACTIVE_CONTEXT_NOT_FOUND",
                "No active context segment exists.",
            )

        if result.status == MessageWriteStatus.PROCESSING_GATE_CLOSED:
            raise AppException(
                409,
                "PROCESSING_GATE_CLOSED",
                "Document ingestion is in progress. Please wait before sending a message.",
            )

        if result.status != MessageWriteStatus.CREATED or result.message is None:
            raise AppException(
                500,
                "MESSAGE_WRITE_FAILED",
                "The message could not be created.",
            )

        # Runs after the message is committed; failure never rolls it back.
        if role == "user" and self.retrieval_runs is not None:
            self.retrieval_runs.record(
                owner_id=owner_id,
                conversation_id=conversation_id,
                message_id=result.message["id"],
                query=content,
                attachments=attachments,
            )

        return self._serialize_message(result.message)

    def list_messages(
        self,
        conversation_id,
        owner_id,
        limit=50,
        offset=0,
    ):
        conversation = self.conversation_repository.get_by_id(
            conversation_id,
            owner_id,
        )

        if conversation is None:
            raise AppException(
                404,
                "CONVERSATION_NOT_FOUND",
                "Conversation not found.",
            )

        messages = self.message_repository.list_by_conversation(
            conversation_id,
            limit=limit,
            offset=offset,
        )

        total = self.message_repository.count_by_conversation(
            conversation_id
        )

        return {
            "items": [
                self._serialize_message(message)
                for message in messages
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
