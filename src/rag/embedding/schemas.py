
from dataclasses import dataclass
from typing import Literal


EmbeddingInputType = Literal["document", "query"]


@dataclass(frozen=True)
class EmbeddingUsage:
    input_tokens: int | None = None
    total_tokens: int | None = None
    is_estimated: bool = False


@dataclass(frozen=True)
class EmbeddingResponse:
    provider: str
    model: str
    dimension: int
    embeddings: list[list[float]]
    usage: EmbeddingUsage | None = None
