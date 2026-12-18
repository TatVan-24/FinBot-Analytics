
from rag.embedding.schemas import EmbeddingResponse, EmbeddingUsage
from rag.embedding.service import EmbeddingService


class FakeProvider:
    def __init__(self):
        self.calls = []

    def embed(self, texts, input_type):
        self.calls.append((list(texts), input_type))

        return EmbeddingResponse(
            provider="fake",
            model="test-model",
            dimension=2,
            embeddings=[[0.1, 0.2] for _ in texts],
            usage=EmbeddingUsage(
                input_tokens=len(texts) * 5,
                total_tokens=len(texts) * 5,
            ),
        )


class FakeTracker:
    def __init__(self):
        self.events = []

    def record(self, event):
        self.events.append(event)


def test_batching_preserves_input_order():
    provider = FakeProvider()
    service = EmbeddingService(provider, batch_size=2)

    result = service.embed(["a", "b", "c", "d", "e"], "document")

    assert [len(call[0]) for call in provider.calls] == [2, 2, 1]
    assert len(result.embeddings) == 5


def test_batching_preserves_input_type():
    provider = FakeProvider()
    service = EmbeddingService(provider, batch_size=2)

    service.embed(["a", "b", "c"], "query")

    assert all(call[1] == "query" for call in provider.calls)


def test_batching_aggregates_token_usage():
    provider = FakeProvider()
    service = EmbeddingService(provider, batch_size=2)

    result = service.embed(["a", "b", "c"], "document")

    assert result.usage.input_tokens == 15
    assert result.usage.total_tokens == 15


def test_usage_tracker_records_operation():
    provider = FakeProvider()
    tracker = FakeTracker()

    service = EmbeddingService(
        provider,
        batch_size=2,
        usage_tracker=tracker,
    )

    service.embed(["a", "b", "c"], "query")

    assert len(tracker.events) == 1

    event = tracker.events[0]
    assert event.operation == "query"
    assert event.input_count == 3
    assert event.status == "success"
    assert event.input_tokens == 15
