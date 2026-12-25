import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import core.database as backend_database
from core.database import init_db
from repositories.chunk_repository import ChunkRepository
from repositories.document_repository import DocumentRepository
from repositories.document_write_contracts import DocumentWriteStatus
from repositories.ingestion_authorization_outbox_repository import (
    IngestionAuthorizationOutboxRepository,
)
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.rag_namespace_repository import RagNamespaceRepository
from services.ingestion_stage2_service import Stage2IngestionService
from worker.authorization_sync import IngestionAuthorizationOutboxConsumer

from rag.chunking.structure_aware import CHUNKER_IMPLEMENTATION_VERSION
from rag.embedding.schemas import EmbeddingResponse
from rag.embedding.service import EmbeddingService
from rag.indexing.service import IndexingService
from rag.indexing.store import SQLiteIndexStore
from rag.retrieval.service import RetrievalService as RAGRetrievalService

from services.retrieval_service import RetrievalService
from core.exceptions import AppException

from app import app
from api.dependencies.auth import get_current_user_id
from api.routes.conversations import get_retrieval_service
from rag.chunking.identity import generate_chunk_id
from repositories.ingestion_batch_repository import IngestionBatchRepository

OWNER_ID = "user-1"
GENERATION_ID = "gen-e2e-active"
CHUNK_TEXT = "Test financial content"

EMBEDDING_PROVIDER = "fake"
EMBEDDING_MODEL = "fake-model"
EMBEDDING_DIMENSION = 3


class FakeEmbeddingProvider:
    """Deterministic embeddings without external API calls."""

    def embed(self, texts, input_type):
        return EmbeddingResponse(
            provider=EMBEDDING_PROVIDER,
            model=EMBEDDING_MODEL,
            dimension=EMBEDDING_DIMENSION,
            embeddings=[
                [0.1, 0.2, 0.3]
                for _ in texts
            ],
            usage=None,
        )


@pytest.fixture
def e2e_setup(tmp_path, monkeypatch):
    # 1. Isolated Backend database.
    backend_db_path = tmp_path / "backend" / "app.db"
    backend_db_path.parent.mkdir(parents=True)

    monkeypatch.setattr(
        backend_database,
        "DATABASE_PATH",
        backend_db_path,
    )
    init_db()

    # 2. Independent RAG database.
    index_db_path = tmp_path / "rag" / "index.db"
    index_db_path.parent.mkdir(parents=True)

    index_store = SQLiteIndexStore(db_path=index_db_path)

    # 3. Backend repositories.
    doc_repo = DocumentRepository()
    chunk_repo = ChunkRepository()
    job_repo = IngestionJobRepository()
    batch_repo = IngestionBatchRepository()
    namespace_repo = RagNamespaceRepository()

    namespace_repo.ensure_default_namespace()

    # 4. Matching generation descriptors.
    compatibility = {
        "embedding": {
            "provider": EMBEDDING_PROVIDER,
            "model": EMBEDDING_MODEL,
            "dimension": EMBEDDING_DIMENSION,
        },
        "chunking": {
            "implementation_version": CHUNKER_IMPLEMENTATION_VERSION,
            "config": {
                "strategy": "structure_aware",
            },
        },
    }

    # Backend generation remains BUILDING while test data is indexed.
    namespace_repo.create_generation(
        generation_id=GENERATION_ID,
        compatibility=compatibility,
    )

    # RAG generation starts OPEN.
    index_store.generations.create_generation(
        generation_id=GENERATION_ID,
        creation_operation_id="e2e-create-generation",
        compatibility=compatibility,
    )

    # 5. Real Stage 2 indexing path with deterministic embeddings.
    embedding_service = EmbeddingService(
        provider=FakeEmbeddingProvider(),
        expected_dimension=EMBEDDING_DIMENSION,
    )

    indexing_service = IndexingService(
        embedding_service=embedding_service,
        store=index_store,
    )

    stage2_service = Stage2IngestionService(
        chunk_repo=chunk_repo,
        namespace_repo=namespace_repo,
        embedding_service=embedding_service,
        indexing_service=indexing_service,
    )

    # 6. Real Outbox -> Authorization Mirror synchronization.
    outbox_repo = IngestionAuthorizationOutboxRepository()

    authorization_consumer = IngestionAuthorizationOutboxConsumer(
        outbox_repo=outbox_repo,
        authorization_mirror=index_store.authorization_mirror,
    )

    rag_retrieval = RAGRetrievalService(
        embedding_service=embedding_service,
        store=index_store,
    )

    retrieval_service = RetrievalService(
        document_repo=doc_repo,
        namespace_repo=namespace_repo,
        chunk_repo=chunk_repo,
        rag_retrieval_service=rag_retrieval,
    )

    return {
        "doc_repo": doc_repo,
        "chunk_repo": chunk_repo,
        "job_repo": job_repo,
        "namespace_repo": namespace_repo,
        "index_store": index_store,
        "stage2_service": stage2_service,
        "authorization_consumer": authorization_consumer,
        "retrieval_service": retrieval_service,
        "gen_id": GENERATION_ID,
        "batch_repo": batch_repo,
        "compatibility": compatibility,
    }


def process_test_batch(e2e, owner_id, document_job_pairs):
    now = datetime.now(timezone.utc).isoformat()

    batch_result = e2e["batch_repo"].create_batch_atomic(
        owner_id=owner_id,
        namespace_id="default",
        generation_id=e2e["gen_id"],
        compatibility=e2e["compatibility"],
        document_job_pairs=document_job_pairs,
        now=now,
    )

    assert batch_result.status == DocumentWriteStatus.CREATED

    batch = batch_result.data

    transition = e2e["batch_repo"].update_status(
        batch_id=batch["id"],
        owner_id=owner_id,
        expected_status="provisioning",
        new_status="queued",
        now=now,
    )
    assert transition.status == DocumentWriteStatus.UPDATED

    for doc_id, job_id in document_job_pairs:
        claim_result = e2e["job_repo"].claim_next_job(
            owner_id=owner_id,
            now=now,
        )

        assert claim_result.status == DocumentWriteStatus.UPDATED
        claim = claim_result.data

        assert claim["document_id"] == doc_id
        assert claim["generation_id"] == e2e["gen_id"]

        drained_events = e2e["authorization_consumer"].drain()
        assert drained_events >= 1

        e2e["stage2_service"].process_stage2(
            document_id=doc_id,
            owner_id=owner_id,
            job_id=job_id,
            generation_id=claim["generation_id"],
            claim_generation=claim["claim_generation"],
            claim_id=claim["claim_id"],
        )

        finalize_result = e2e["job_repo"].finalize_ingestion_claim(
            job_id=job_id,
            owner_id=owner_id,
            document_id=doc_id,
            claim_generation=claim["claim_generation"],
            claim_id=claim["claim_id"],
            now=now,
        )
        assert finalize_result.status == DocumentWriteStatus.UPDATED


def create_test_document_and_chunks(
    e2e,
    owner_id,
    doc_id,
    status="ready",
    defer_processing=False,
):
    """Create document/chunks and execute the real Stage 2 authorization path."""

    now = datetime.now(timezone.utc).isoformat()

    # A document intended to become ready must enter ingestion as uploaded.
    initial_status = "uploaded" if status == "ready" else status

    document = {
        "id": doc_id,
        "owner_id": owner_id,
        "filename": f"{doc_id}.txt",
        "file_extension": ".txt",
        "content_type": "text/plain",
        "size_bytes": len(CHUNK_TEXT),
        "storage_key": f"test/{doc_id}.txt",
        "status": initial_status,
        "created_at": now,
        "updated_at": now,
    }

    e2e["doc_repo"].create(document)

    job_id = f"job-{doc_id}"

    create_job_result = e2e["job_repo"].create(
        {
            "id": job_id,
            "owner_id": owner_id,
            "document_id": doc_id,
            "job_type": "document_ingestion",
            "status": "queued",
            "attempt": 0,
            "error_message": None,
            "started_at": None,
            "completed_at": None,
            "created_at": now,
            "updated_at": now,
        },
        now=now,
    )

    assert create_job_result.status == DocumentWriteStatus.CREATED

    # Backend chunk identity must match the RAG deterministic identity.
    chunk_id = generate_chunk_id(
        doc_id,
        1,
        CHUNK_TEXT,
    )

    chunk_result = e2e["chunk_repo"].create_many(
        [
            {
                "id": chunk_id,
                "document_id": doc_id,
                "owner_id": owner_id,
                "chunk_index": 1,
                "content": CHUNK_TEXT,
                "token_count": 3,
                "metadata_json": json.dumps(
                    {
                        "schema_version": "1.0",
                        "char_count": len(CHUNK_TEXT),
                        "token_count": 3,
                        "source_type": "txt",
                        "source_block_ids": ["block-1"],
                        "page_numbers": [],
                        "heading_context": [],
                        "block_types": ["paragraph"],
                        "chunker_strategy": "structure_aware",
                        "chunker_config": {},
                    }
                ),
                "created_at": now,
            }
        ],
        job_id=job_id,
        now=now,
    )

    assert chunk_result.status == DocumentWriteStatus.CREATED

    if defer_processing:
        return doc_id, chunk_id

    process_test_batch(
        e2e,
        owner_id,
        [(doc_id, job_id)],
    )

    return doc_id, chunk_id


def activate_retrieval_generation(e2e):
    """Seal the indexed RAG generation and activate its Backend counterpart."""

    # RAG: OPEN -> SEALED.
    e2e["index_store"].generations.seal_generation(
        e2e["gen_id"],
    )

    # Backend: BUILDING -> VALIDATING -> READY -> ACTIVE.
    e2e["namespace_repo"].mark_generation_validating(
        e2e["gen_id"],
    )
    e2e["namespace_repo"].mark_generation_ready(
        e2e["gen_id"],
    )
    e2e["namespace_repo"].activate_generation(
        e2e["gen_id"],
    )


@pytest.fixture
def api_client(e2e_setup):
    """Override authentication and retrieval dependencies for API testing."""

    app.dependency_overrides[get_current_user_id] = lambda: OWNER_ID
    app.dependency_overrides[get_retrieval_service] = (
        lambda: e2e_setup["retrieval_service"]
    )

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_retrieval_e2e_workspace_scope(e2e_setup):
    """Workspace scope must only include ready documents."""

    doc_ready, chunk_ready = create_test_document_and_chunks(
        e2e_setup,
        OWNER_ID,
        "doc-ready",
        status="ready",
    )

    create_test_document(
        e2e_setup,
        OWNER_ID,
        "doc-processing",
        status="processing",
    )

    activate_retrieval_generation(e2e_setup)

    citations = e2e_setup["retrieval_service"].retrieve(
        query="financial",
        owner_id=OWNER_ID,
        attachments=None,
    )

    assert len(citations) == 1
    assert citations[0]["chunk_id"] == chunk_ready
    assert citations[0]["document_id"] == doc_ready
    assert citations[0]["text"] == CHUNK_TEXT


def test_retrieval_e2e_explicit_attachments_scope(e2e_setup):
    """Explicit attachments must restrict scope strictly to requested IDs."""

    doc_a, chunk_a = create_test_document_and_chunks(
        e2e_setup,
        OWNER_ID,
        "doc-a",
        defer_processing=True,
    )

    create_test_document_and_chunks(
        e2e_setup,
        OWNER_ID,
        "doc-b",
        defer_processing=True,
    )

    process_test_batch(
        e2e_setup,
        OWNER_ID,
        [
            ("doc-a", "job-doc-a"),
            ("doc-b", "job-doc-b"),
        ],
    )

    activate_retrieval_generation(e2e_setup)

    citations = e2e_setup["retrieval_service"].retrieve(
        query="financial",
        owner_id=OWNER_ID,
        attachments=[doc_a],
    )

    assert len(citations) == 1
    assert citations[0]["chunk_id"] == chunk_a
    assert citations[0]["document_id"] == doc_a


def test_retrieval_e2e_empty_scope_short_circuit(e2e_setup):
    """Empty scope must return [] without generation lookup or RAG search."""

    create_test_document(
        e2e_setup,
        OWNER_ID,
        "doc-processing",
        status="processing",
    )

    # Deliberately do not activate the generation.
    # Empty scope must short-circuit before generation lookup.
    citations = e2e_setup["retrieval_service"].retrieve(
        query="financial",
        owner_id=OWNER_ID,
        attachments=None,
    )

    assert citations == []


def test_retrieval_e2e_owner_isolation(e2e_setup):
    """A user must not retrieve another owner's document."""

    doc_id, _ = create_test_document_and_chunks(
        e2e_setup,
        "user-1",
        "doc-owner1",
        status="ready",
    )

    # Explicit attachment is ineligible for user-2.
    # Scope resolution must return empty without querying RAG.
    citations = e2e_setup["retrieval_service"].retrieve(
        query="financial",
        owner_id="user-2",
        attachments=[doc_id],
    )

    assert citations == []


def test_retrieval_e2e_missing_active_generation(
    e2e_setup,
    monkeypatch,
):
    """Missing active generation must fail closed with a specific AppException."""

    create_test_document_and_chunks(
        e2e_setup,
        OWNER_ID,
        "doc-ready-no-active-generation",
        status="ready",
    )

    monkeypatch.setattr(
        e2e_setup["namespace_repo"],
        "get_active_generation",
        lambda namespace: None,
    )

    with pytest.raises(AppException) as exc_info:
        e2e_setup["retrieval_service"].retrieve(
            query="financial",
            owner_id=OWNER_ID,
            attachments=None,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "NO_ACTIVE_GENERATION"


def test_retrieval_e2e_api_integration(
    api_client,
    e2e_setup,
):
    """The API must return citations hydrated from Backend-owned chunks."""

    # 1. Create or retrieve the persistent conversation.
    conversation_response = api_client.post(
        "/api/v1/conversations",
        json={"title": "Test Retrieval"},
    )

    assert conversation_response.status_code == 201
    conversation_id = conversation_response.json()["id"]

    # 2. Create and index the document through authorized Stage 2.
    doc_id, chunk_id = create_test_document_and_chunks(
        e2e_setup,
        OWNER_ID,
        "doc-api-1",
    )

    activate_retrieval_generation(e2e_setup)

    # 3. Retrieve through the actual API endpoint.
    response = api_client.post(
        f"/api/v1/conversations/{conversation_id}/retrieve",
        json={
            "query": "financial",
            "attachments": [doc_id],
        },
    )

    # 4. Validate response and citation identity.
    assert response.status_code == 200

    data = response.json()

    assert "citations" in data
    assert len(data["citations"]) == 1

    citation = data["citations"][0]

    assert citation["chunk_id"] == chunk_id
    assert citation["document_id"] == doc_id
    assert citation["chunk_index"] == 1
    assert citation["text"] == CHUNK_TEXT
    assert citation["metadata"]["source_block_ids"] == ["block-1"]
    assert isinstance(citation["score"], float)


def create_test_document(e2e, owner_id, doc_id, status):
    now = datetime.now(timezone.utc).isoformat()

    document = {
        "id": doc_id,
        "owner_id": owner_id,
        "filename": f"{doc_id}.txt",
        "file_extension": ".txt",
        "content_type": "text/plain",
        "size_bytes": len(CHUNK_TEXT),
        "storage_key": f"test/{doc_id}.txt",
        "status": status,
        "created_at": now,
        "updated_at": now,
    }

    e2e["doc_repo"].create(document)
    return doc_id