
from typing import Protocol, Sequence

from rag.embedding.schemas import (
    EmbeddingInputType,
    EmbeddingResponse,
)


class EmbeddingProvider(Protocol):
    def embed(
        self,
        texts: Sequence[str],
        input_type: EmbeddingInputType,
    ) -> EmbeddingResponse:
        """Generate embeddings for a batch of texts."""
        ...
