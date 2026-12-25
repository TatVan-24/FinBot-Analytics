import pytest

from core.config import Settings


def test_retrieval_top_k_defaults_to_15(monkeypatch):
    monkeypatch.delenv("RAG_RETRIEVAL_TOP_K", raising=False)
    settings = Settings()
    assert settings.retrieval_top_k == 15


def test_retrieval_top_k_reads_rag_env(monkeypatch):
    monkeypatch.setenv("RAG_RETRIEVAL_TOP_K", "25")
    settings = Settings()
    assert settings.retrieval_top_k == 25


def test_retrieval_top_k_ignores_legacy_env(monkeypatch):
    monkeypatch.delenv("RAG_RETRIEVAL_TOP_K", raising=False)
    monkeypatch.setenv("RETRIEVAL_TOP_K", "99")
    settings = Settings()
    assert settings.retrieval_top_k == 15


@pytest.mark.parametrize("value", ["0", "-1", "-15"])
def test_retrieval_top_k_rejects_non_positive(monkeypatch, value):
    monkeypatch.setenv("RAG_RETRIEVAL_TOP_K", value)
    with pytest.raises(Exception):
        Settings()