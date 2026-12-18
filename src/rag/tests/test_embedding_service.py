
import pytest

from rag.embedding.schemas import EmbeddingResponse
from rag.embedding.service import EmbeddingService


class FakeEmbeddingProvider:
    def __init__(self, response):
        self.response = response
        self.received_texts = None
        self.received_input_type = None

    def embed(self, texts, input_type):
        self.received_texts = list(texts)
        self.received_input_type = input_type
        return self.response


def make_response(embeddings=None, dimension=3):
    return EmbeddingResponse(
        provider="fake",
        model="test-model",
        dimension=dimension,
        embeddings=embeddings or [[0.1, 0.2, 0.3]],
    )


def test_embed_returns_valid_response():
    response = make_response()
    provider = FakeEmbeddingProvider(response)
    service = EmbeddingService(provider, expected_dimension=3)

    result = service.embed(["hello"], "document")

    assert result == response
    assert provider.received_texts == ["hello"]
    assert provider.received_input_type == "document"


def test_embed_supports_query_input_type():
    provider = FakeEmbeddingProvider(make_response())
    service = EmbeddingService(provider)

    service.embed(["hello"], "query")

    assert provider.received_input_type == "query"


def test_rejects_empty_input():
    provider = FakeEmbeddingProvider(make_response())
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="must not be empty"):
        service.embed([], "document")


@pytest.mark.parametrize("texts", [[""], ["  "], ["hello", ""]])
def test_rejects_blank_text(texts):
    provider = FakeEmbeddingProvider(make_response())
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="non-empty strings"):
        service.embed(texts, "document")


def test_rejects_wrong_embedding_count():
    provider = FakeEmbeddingProvider(make_response())
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="count"):
        service.embed(["one", "two"], "document")


def test_rejects_wrong_configured_dimension():
    provider = FakeEmbeddingProvider(make_response(dimension=3))
    service = EmbeddingService(provider, expected_dimension=1024)

    with pytest.raises(ValueError, match="configured dimension"):
        service.embed(["hello"], "document")


def test_rejects_vector_with_wrong_dimension():
    response = make_response(embeddings=[[0.1, 0.2]], dimension=3)
    provider = FakeEmbeddingProvider(response)
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="invalid dimension"):
        service.embed(["hello"], "document")


@pytest.mark.parametrize("invalid_value", [float("nan"), float("inf"), float("-inf")])
def test_rejects_non_finite_vector_values(invalid_value):
    response = make_response(embeddings=[[0.1, invalid_value, 0.3]])
    provider = FakeEmbeddingProvider(response)
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="invalid values"):
        service.embed(["hello"], "document")


def test_rejects_empty_vector():
    response = make_response(embeddings=[[]], dimension=3)
    provider = FakeEmbeddingProvider(response)
    service = EmbeddingService(provider)

    with pytest.raises(ValueError, match="invalid dimension"):
        service.embed(["hello"], "document")
