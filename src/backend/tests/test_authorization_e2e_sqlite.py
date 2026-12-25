import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import core.database as backend_database
from core.database import init_db
from repositories.chunk_repository import ChunkRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.ingestion_authorization_outbox_repository import (
    IngestionAuthorizationOutboxRepository,
)
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.rag_namespace_repository import RagNamespaceRepository
from services.ingestion_stage2_service import Stage2IngestionService
from worker.authorization_sync import (
    AuthorizationSyncError,
    IngestionAuthorizationOutboxConsumer,
)

from rag.embedding.schemas import EmbeddingResponse
from rag.embedding.service import EmbeddingService
from rag.indexing.service import IndexingService
from rag.indexing.store import SQLiteIndexStore
from rag.chunking.identity import generate_chunk_id
from rag.chunking.structure_aware import CHUNKER_IMPLEMENTATION_VERSION
from repositories.ingestion_batch_repository import IngestionBatchRepository

CHUNK_TEXT = "Financial analysis E2E test chunk."

OWNER_ID = "e2e-user"
DOCUMENT_ID = "e2e-document"
JOB_ID = "e2e-job"
GENERATION_ID = "e2e-generation"

EMBEDDING_PROVIDER = "test-provider"
EMBEDDING_MODEL = "test-model"
EMBEDDING_DIMENSION = 3


class DeterministicEmbeddingProvider:
    """Fake provider: deterministic vectors, no external API."""

    def embed(self, texts, input_type):
        return EmbeddingResponse(
            provider=EMBEDDING_PROVIDER,
            model=EMBEDDING_MODEL,
            dimension=EMBEDDING_DIMENSION,
            embeddings=[
                [float(index + 1), 0.25, 0.5]
                for index, _ in enumerate(texts)
            ],
            usage=None,
        )


def _connect(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


@pytest.fixture
def e2e(tmp_path, monkeypatch):
    # ---------------------------------------------------------
    # 1. Backend DB: isolated app.db, initialized by real schema
    # ---------------------------------------------------------
    backend_path = tmp_path / "backend" / "app.db"
    backend_path.parent.mkdir(parents=True)

    monkeypatch.setattr(
        backend_database,
        "DATABASE_PATH",
        backend_path,
    )
    init_db()

    # ---------------------------------------------------------
    # 2. RAG DB: independent index.db
    # ---------------------------------------------------------
    index_path = tmp_path / "rag" / "index.db"
    index_path.parent.mkdir(parents=True)

    index_store = SQLiteIndexStore(db_path=index_path)

    # ---------------------------------------------------------
    # 3. Create Backend document + queued job.
    #    Claim itself must be performed by the real repository.
    # ---------------------------------------------------------
    now = datetime.now(timezone.utc)
    now_text = now.isoformat()

    with backend_database.get_db() as db:
        db.execute(
            """
            INSERT INTO documents (
                id, owner_id, filename, file_extension,
                content_type, size_bytes, storage_key,
                status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'uploaded', ?, ?)
            """,
            (
                DOCUMENT_ID,
                OWNER_ID,
                "e2e.txt",
                ".txt",
                "text/plain",
                20,
                "e2e-storage-key",
                now_text,
                now_text,
            ),
        )

    job_repo = IngestionJobRepository()
    create_result = job_repo.create(
        {
            "id": JOB_ID,
            "owner_id": OWNER_ID,
            "document_id": DOCUMENT_ID,
            "job_type": "document_ingestion",
            "status": "queued",
            "attempt": 0,
            "error_message": None,
            "started_at": None,
            "completed_at": None,
            "created_at": now_text,
            "updated_at": now_text,
        },
        now=now_text,
    )
    assert create_result.status == DocumentWriteStatus.CREATED

    # ✅ THAY ĐỔI 1: Dùng deterministic chunk_id và chunk_index=1
    chunk_id = generate_chunk_id(
        DOCUMENT_ID,
        1,
        CHUNK_TEXT,
    )

    chunk_result = ChunkRepository().create_many(
        [
            {
                "id": chunk_id,
                "document_id": DOCUMENT_ID,
                "owner_id": OWNER_ID, 
                "chunk_index": 1,
                "content": CHUNK_TEXT,
                "token_count": 6,
                "created_at": now_text,
                "metadata_json": json.dumps({
                    "schema_version": "1.0",
                    "source_type": "txt",
                    "source_block_ids": ["block-1"],
                    "page_numbers": [],
                    "heading_context": [],
                    "block_types": ["paragraph"],
                    "chunker_strategy": "structure_aware",
                    "chunker_config": {},
                }),
            }
        ],
        job_id=JOB_ID,
        now=now_text,
    )
    assert chunk_result.status == DocumentWriteStatus.CREATED

    # ---------------------------------------------------------
    # 4. Create matching Backend building generation.
    # ---------------------------------------------------------
    namespace_repo = RagNamespaceRepository()
    namespace_repo.ensure_default_namespace()

    chunking_contract = {
        "implementation_version": CHUNKER_IMPLEMENTATION_VERSION,
        "config": {
            "strategy": "structure_aware",
        },
    }

    compatibility = {
        "embedding": {
            "provider": EMBEDDING_PROVIDER,
            "model": EMBEDDING_MODEL,
            "dimension": EMBEDDING_DIMENSION,
        },
        "chunking": chunking_contract,
    }

    namespace_repo.create_generation(
        GENERATION_ID,
        compatibility=compatibility,
    )

    # ---------------------------------------------------------
    # 5. Create matching OPEN generation in RAG index.db.
    # ---------------------------------------------------------
    index_store.generations.create_generation(
        generation_id=GENERATION_ID,
        creation_operation_id="e2e-create-generation",
        compatibility=compatibility,
    )

    batch_repo = IngestionBatchRepository()

    batch_result = batch_repo.create_batch_atomic(
        owner_id=OWNER_ID,
        namespace_id="default",
        generation_id=GENERATION_ID,
        compatibility=compatibility,
        document_job_pairs=[(DOCUMENT_ID, JOB_ID)],
        now=now_text,
    )
    assert batch_result.status == DocumentWriteStatus.CREATED

    queued_result = batch_repo.update_status(
        batch_id=batch_result.data["id"],
        owner_id=OWNER_ID,
        expected_status="provisioning",
        new_status="queued",
        now=now_text,
    )
    assert queued_result.status == DocumentWriteStatus.UPDATED

    embedding_service = EmbeddingService(
        provider=DeterministicEmbeddingProvider(),
        expected_dimension=EMBEDDING_DIMENSION,
    )
    indexing_service = IndexingService(
        embedding_service=embedding_service,
        store=index_store,
    )
    stage2_service = Stage2IngestionService(
        chunk_repo=ChunkRepository(),
        namespace_repo=namespace_repo,
        embedding_service=embedding_service,
        indexing_service=indexing_service,
    )

    outbox_repo = IngestionAuthorizationOutboxRepository()
    consumer = IngestionAuthorizationOutboxConsumer(
        outbox_repo=outbox_repo,
        authorization_mirror=index_store.authorization_mirror,
    )

    return {
        "backend_path": backend_path,
        "index_path": index_path,
        "job_repo": job_repo,
        "outbox_repo": outbox_repo,
        "index_store": index_store,
        "consumer": consumer,
        "stage2": stage2_service,
        "now": now,
        "chunk_id": chunk_id,
    }


def _claim(e2e):
    result = e2e["job_repo"].claim_next_job(
        owner_id=OWNER_ID,
        now=e2e["now"].isoformat(),
    )
    assert result.status == DocumentWriteStatus.UPDATED
    assert result.data["id"] == JOB_ID
    return result.data


def _run_stage2(e2e, claim):
    e2e["stage2"].process_stage2(
        document_id=DOCUMENT_ID,
        owner_id=OWNER_ID,
        job_id=JOB_ID,
        generation_id=claim["generation_id"],
        claim_generation=claim["claim_generation"],
        claim_id=claim["claim_id"],
    )


def _indexed_rows(index_path):
    with _connect(index_path) as db:
        return db.execute(
            """
            SELECT generation_id, chunk_id, vector_json
            FROM indexed_chunks
            ORDER BY generation_id, chunk_id
            """
        ).fetchall()


def _authorization_rows(index_path):
    with _connect(index_path) as db:
        return db.execute(
            """
            SELECT job_id, owner_id, claim_generation,
                   claim_id, last_sequence
            FROM rag_authorizations
            """
        ).fetchall()


def _applied_event_count(index_path):
    with _connect(index_path) as db:
        return db.execute(
            "SELECT COUNT(*) FROM applied_authorization_events"
        ).fetchone()[0]


def test_real_outbox_mirror_then_stage2_writes_vector(e2e):
    claim = _claim(e2e)

    # Before synchronization, RAG must not authorize this claim.
    with pytest.raises(PermissionError):
        _run_stage2(e2e, claim)

    # Real Outbox -> real AuthorizationMirror, separate SQLite files.
    assert e2e["consumer"].drain() == 1

    authorization = _authorization_rows(e2e["index_path"])
    assert len(authorization) == 1
    assert authorization[0]["job_id"] == JOB_ID
    assert authorization[0]["owner_id"] == OWNER_ID
    assert authorization[0]["claim_generation"] == claim["claim_generation"]
    assert authorization[0]["claim_id"] == claim["claim_id"]

    # Real Stage 2 -> real IndexingService -> real SQLiteIndexStore.
    _run_stage2(e2e, claim)

    rows = _indexed_rows(e2e["index_path"])
    assert len(rows) == 1
    assert rows[0]["generation_id"] == GENERATION_ID
    assert rows[0]["chunk_id"] == e2e["chunk_id"]
    assert json.loads(rows[0]["vector_json"]) == [1.0, 0.25, 0.5]


def test_restart_reopens_existing_index_and_keeps_cursor_and_authorization(e2e):
    claim = _claim(e2e)
    assert e2e["consumer"].drain() == 1

    old_cursor = e2e["index_store"].authorization_mirror.get_last_sequence()
    old_authorizations = _authorization_rows(e2e["index_path"])

    # Simulate process restart: close/reopen through a new store instance.
    restarted_store = SQLiteIndexStore(db_path=e2e["index_path"])

    assert restarted_store.authorization_mirror.get_last_sequence() == old_cursor
    assert _authorization_rows(e2e["index_path"]) == old_authorizations

    restarted_consumer = IngestionAuthorizationOutboxConsumer(
        outbox_repo=e2e["outbox_repo"],
        authorization_mirror=restarted_store.authorization_mirror,
    )

    # No duplicate apply is needed; history is already represented by cursor.
    assert restarted_consumer.drain() == 0
    assert _applied_event_count(e2e["index_path"]) == 1

    _run_stage2(e2e, claim)
    assert len(_indexed_rows(e2e["index_path"])) == 1


def test_new_empty_mirror_replays_acknowledged_outbox_history(e2e):
    claim = _claim(e2e)
    assert e2e["consumer"].drain() == 1

    # A fresh, independent RAG DB has no mirror cursor or authorization.
    rebuilt_path = e2e["index_path"].parent / "rebuilt-index.db"
    rebuilt_store = SQLiteIndexStore(db_path=rebuilt_path)

    rebuilt_consumer = IngestionAuthorizationOutboxConsumer(
        outbox_repo=e2e["outbox_repo"],
        authorization_mirror=rebuilt_store.authorization_mirror,
    )

    # Replays the already-ACKed event from retained Outbox history.
    assert rebuilt_consumer.drain() == 1
    assert rebuilt_store.authorization_mirror.get_last_sequence() == 1
    assert len(_authorization_rows(rebuilt_path)) == 1
    assert _applied_event_count(rebuilt_path) == 1

    # Prepare the generation in the rebuilt DB and prove the replayed
    # authorization can be consumed by the actual Stage 2 indexing path.
    # ✅ THAY ĐỔI 2: Dùng CHUNKER_IMPLEMENTATION_VERSION đã import ở đầu file
    rebuilt_store.generations.create_generation(
        generation_id=GENERATION_ID,
        creation_operation_id="e2e-rebuild-generation",
        compatibility={
            "embedding": {
                "provider": EMBEDDING_PROVIDER,
                "model": EMBEDDING_MODEL,
                "dimension": EMBEDDING_DIMENSION,
            },
            "chunking": {
                "implementation_version": CHUNKER_IMPLEMENTATION_VERSION,
                "config": {"strategy": "structure_aware"},
            },
        },
    )

    embedding_service = EmbeddingService(
        provider=DeterministicEmbeddingProvider(),
        expected_dimension=EMBEDDING_DIMENSION,
    )
    rebuilt_stage2 = Stage2IngestionService(
        chunk_repo=ChunkRepository(),
        namespace_repo=RagNamespaceRepository(),
        embedding_service=embedding_service,
        indexing_service=IndexingService(
            embedding_service=embedding_service,
            store=rebuilt_store,
        ),
    )

    rebuilt_stage2.process_stage2(
        document_id=DOCUMENT_ID,
        owner_id=OWNER_ID,
        job_id=JOB_ID,
        generation_id=claim["generation_id"],
        claim_generation=claim["claim_generation"],
        claim_id=claim["claim_id"],
    )

    assert len(_indexed_rows(rebuilt_path)) == 1


def test_ack_failure_retries_ack_without_reapplying_mirror_event(e2e, monkeypatch):
    _claim(e2e)

    outbox_repo = e2e["outbox_repo"]
    original_acknowledge = outbox_repo.acknowledge
    calls = {"count": 0}

    # ✅ THAY ĐỔI 3: Mô phỏng ACK failure bằng SimpleNamespace + INVALID_TRANSITION
    def fail_first_ack(sequence, delivered_at=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return SimpleNamespace(
                status=DocumentWriteStatus.INVALID_TRANSITION,
                data=None,
            )
        return original_acknowledge(sequence, delivered_at)

    monkeypatch.setattr(outbox_repo, "acknowledge", fail_first_ack)

    # First drain: mirror commits; ACK fails.
    with pytest.raises(AuthorizationSyncError, match="acknowledge failed"):
        e2e["consumer"].drain()

    assert e2e["index_store"].authorization_mirror.get_last_sequence() == 1
    assert _applied_event_count(e2e["index_path"]) == 1

    # Restore ACK and retry. Consumer must ACK only, not reapply event.
    monkeypatch.setattr(outbox_repo, "acknowledge", original_acknowledge)

    assert e2e["consumer"].drain() == 0
    assert _applied_event_count(e2e["index_path"]) == 1

    with _connect(e2e["backend_path"]) as db:
        delivered_at = db.execute(
            """
            SELECT delivered_at
            FROM ingestion_authorization_outbox
            WHERE sequence = 1
            """
        ).fetchone()["delivered_at"]

    assert delivered_at is not None