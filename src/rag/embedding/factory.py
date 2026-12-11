from rag.embedding.config import get_embedding_settings
from rag.embedding.nvidia_provider import NvidiaEmbeddingProvider
from rag.embedding.provider import EmbeddingProvider
from rag.embedding.service import EmbeddingService
from rag.embedding.usage import LoggingUsageTracker


def create_embedding_provider() -> EmbeddingProvider:
    settings = get_embedding_settings()

    if settings.provider == "nvidia":
        return NvidiaEmbeddingProvider(settings=settings)

    raise ValueError(
        f"Unsupported embedding provider: {settings.provider}"
    )


def create_embedding_service() -> EmbeddingService:
    settings = get_embedding_settings()
    provider = create_embedding_provider()

    usage_tracker = (
        LoggingUsageTracker()
        if settings.usage_logging_enabled
        else None
    )

    return EmbeddingService(
        provider=provider,
        expected_dimension=settings.dimension,
        batch_size=settings.batch_size,
        usage_tracker=usage_tracker,
    )