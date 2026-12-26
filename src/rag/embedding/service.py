
import math
import time
from typing import Sequence

from observability import log_event
from rag.embedding.provider import EmbeddingProvider
from rag.embedding.schemas import (
    EmbeddingInputType,
    EmbeddingResponse,
    EmbeddingUsage,
    EmbeddingUsageEvent,
)
from rag.embedding.usage import UsageTracker
import logging
from rag.chunking.schemas import Chunk
from rag.embedding.schemas import EmbeddedChunk

logger = logging.getLogger(__name__)

class EmbeddingService:
    def __init__(
        self,
        provider: EmbeddingProvider,
        expected_dimension: int | None = None,
        batch_size: int = 32,
        usage_tracker: UsageTracker | None = None,
    ) -> None:
        if expected_dimension is not None and expected_dimension <= 0:
            raise ValueError("expected_dimension must be positive")

        if batch_size <= 0:
            raise ValueError("batch_size must be positive")

        self.provider = provider
        self.expected_dimension = expected_dimension
        self.batch_size = batch_size
        self.usage_tracker = usage_tracker

    def embed(
        self,
        texts: Sequence[str],
        input_type: EmbeddingInputType,
    ) -> EmbeddingResponse:
        if input_type not in ("document", "query"):
            raise ValueError("unsupported embedding input type")

        if not texts:
            raise ValueError("texts must not be empty")

        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("texts must contain non-empty strings")

        started = time.perf_counter()

        embeddings = []
        provider_name = "unknown"
        model_name = "unknown"
        input_tokens = 0
        total_tokens = 0
        has_usage = True
        has_input_tokens = True
        has_total_tokens = True
        is_estimated = False
        dimension = None

        try:
            for start in range(0, len(texts), self.batch_size):
                batch = texts[start:start + self.batch_size]

                response = self.provider.embed(batch, input_type)
                self._validate_response(response, len(batch))

                if dimension is None:
                    dimension = response.dimension
                    provider_name = response.provider
                    model_name = response.model
                elif response.dimension != dimension:
                    raise ValueError("embedding dimension changed between batches")
                elif response.provider != provider_name or response.model != model_name:
                    raise ValueError("provider or model changed between batches")

                embeddings.extend(response.embeddings)

                if response.usage is None:
                    has_usage = False
                else:
                    usage = response.usage
                    is_estimated = is_estimated or usage.is_estimated

                    if usage.input_tokens is None:
                        has_input_tokens = False
                    else:
                        input_tokens += usage.input_tokens

                    if usage.total_tokens is None:
                        has_total_tokens = False
                    else:
                        total_tokens += usage.total_tokens

            result = EmbeddingResponse(
                provider=provider_name,
                model=model_name,
                dimension=dimension,
                embeddings=embeddings,
                usage=EmbeddingUsage(
                    input_tokens=input_tokens if has_usage and has_input_tokens else None,
                    total_tokens=total_tokens if has_usage and has_total_tokens else None,
                    is_estimated=is_estimated,
                ) if has_usage else None,
            )

            self._record_usage(
                provider_name, model_name, input_type, len(texts),
                result.usage, started, "success",
            )
            # embedding.completed
            log_event(
                logger, logging.INFO, "embedding.completed",
                log_type="rag",
                provider=provider_name,
                model=model_name,
                dimension=dimension,
                input_count=len(texts),
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
            return result

        except Exception as error:
            log_event(
                logger, logging.ERROR, "embedding.failed",
                log_type="rag",
                provider=provider_name,
                model=model_name,
                error_type=type(error).__name__,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
            self._record_usage(
                provider_name, model_name, input_type, len(texts),
                None, started, "error",
            )
            raise

    def _validate_response(
        self,
        response: EmbeddingResponse,
        expected_count: int,
    ) -> None:
        if not response.provider.strip() or not response.model.strip():
            raise ValueError("provider and model must not be empty")

        if response.dimension <= 0:
            raise ValueError("response dimension must be positive")

        if self.expected_dimension is not None and (
            response.dimension != self.expected_dimension
        ):
            raise ValueError(
                "embedding dimension does not match configured dimension"
            )

        if len(response.embeddings) != expected_count:
            raise ValueError("embedding count does not match input count")

        for index, vector in enumerate(response.embeddings):
            if len(vector) != response.dimension:
                raise ValueError(f"embedding at index {index} has invalid dimension")

            if not all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
                for value in vector
            ):
                raise ValueError(f"embedding at index {index} contains invalid values")

    def _record_usage(
        self,
        provider: str,
        model: str,
        operation: EmbeddingInputType,
        input_count: int,
        usage: EmbeddingUsage | None,
        started: float,
        status: str,
    ) -> None:
        if self.usage_tracker is None:
            return

        try:
            self.usage_tracker.record(
                EmbeddingUsageEvent(
                    provider=provider,
                    model=model,
                    operation=operation,
                    input_count=input_count,
                    input_tokens=usage.input_tokens if usage else None,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    status=status,
                    is_estimated=usage.is_estimated if usage else False,
                )
            )
        except Exception:
            logger.exception("Failed to record embedding usage")

    def embed_chunks(
        self,
        chunks: Sequence[Chunk],
    ) -> list[EmbeddedChunk]:
        if not chunks:
            raise ValueError("chunks must not be empty")

        texts = [chunk.text for chunk in chunks]
        response = self.embed(texts, "document")

        return [
            EmbeddedChunk(
                chunk_id=chunk.chunk_id,
                vector=vector,
                model=response.model,
                dimension=response.dimension,
                provider=response.provider,
            )
            for chunk, vector in zip(chunks, response.embeddings, strict=True)
        ]
