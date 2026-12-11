
import logging
from typing import Protocol

from rag.embedding.schemas import EmbeddingUsageEvent


logger = logging.getLogger(__name__)


class UsageTracker(Protocol):
    def record(self, event: EmbeddingUsageEvent) -> None:
        ...


class LoggingUsageTracker:
    def record(self, event: EmbeddingUsageEvent) -> None:
        logger.info(
            "embedding_usage",
            extra={
                "provider": event.provider,
                "model": event.model,
                "operation": event.operation,
                "input_count": event.input_count,
                "input_tokens": event.input_tokens,
                "latency_ms": round(event.latency_ms, 2),
                "status": event.status,
                "is_estimated": event.is_estimated,
            },
        )
