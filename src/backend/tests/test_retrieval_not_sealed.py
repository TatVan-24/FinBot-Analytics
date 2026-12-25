from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import services.retrieval_service as backend_retrieval
from core.exceptions import AppException
from rag.indexing.generation import GenerationNotSealedError
from services.retrieval_service import RetrievalService


def test_open_active_generation_maps_to_rag_not_synchronized_409(monkeypatch):
    monkeypatch.setattr(backend_retrieval, "get_settings",
                        lambda: SimpleNamespace(retrieval_top_k=15))
    documents = Mock()
    documents.list.return_value = [{"id": "doc-1", "status": "ready"}]
    namespaces = Mock()
    namespaces.get_active_generation.return_value = {"id": "gen-open"}
    rag = Mock()
    rag.retrieve.side_effect = GenerationNotSealedError("generation is not sealed: gen-open")
    service = RetrievalService(documents, namespaces, Mock(), rag)

    with pytest.raises(AppException) as exc_info:
        service.retrieve(query="financial market", owner_id="user-1", attachments=None)

    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "RAG_GENERATION_NOT_SYNCHRONIZED"
    assert "not sealed" in exc_info.value.message
    rag.retrieve.assert_called_once()
