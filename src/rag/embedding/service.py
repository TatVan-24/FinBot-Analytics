
import math
from typing import Sequence

from rag.embedding.provider import EmbeddingProvider
from rag.embedding.schemas import (
    EmbeddingInputType,
    EmbeddingResponse,
)


class EmbeddingService:
    def __init__(
        self,
        provider: EmbeddingProvider,
        expected_dimension: int | None = None,
    ) -> None:
        if expected_dimension is not None and expected_dimension <= 0:
            raise ValueError("expected_dimension must be positive")

        self.provider = provider
        self.expected_dimension = expected_dimension

    def embed(
        self,
        texts: Sequence[str],
        input_type: EmbeddingInputType,
    ) -> EmbeddingResponse:
        if not texts:
            raise ValueError("texts must not be empty")

        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("texts must contain non-empty strings")

        response = self.provider.embed(texts, input_type)

        self._validate_response(response, expected_count=len(texts))
        return response

    def _validate_response(
        self,
        response: EmbeddingResponse,
        expected_count: int,
    ) -> None:
        if not response.provider.strip():
            raise ValueError("response provider must not be empty")

        if not response.model.strip():
            raise ValueError("response model must not be empty")

        if response.dimension <= 0:
            raise ValueError("response dimension must be positive")

        if len(response.embeddings) != expected_count:
            raise ValueError(
                "embedding count does not match input count: "
                f"expected {expected_count}, got {len(response.embeddings)}"
            )

        if (
            self.expected_dimension is not None
            and response.dimension != self.expected_dimension
        ):
            raise ValueError(
                "embedding dimension does not match configured dimension: "
                f"expected {self.expected_dimension}, got {response.dimension}"
            )

        for index, vector in enumerate(response.embeddings):
            if len(vector) != response.dimension:
                raise ValueError(
                    f"embedding at index {index} has invalid dimension: "
                    f"expected {response.dimension}, got {len(vector)}"
                )

            if not all(
                isinstance(value, (int, float))
                and math.isfinite(value)
                for value in vector
            ):
                raise ValueError(
                    f"embedding at index {index} contains invalid values"
                )
