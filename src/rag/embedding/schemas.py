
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


@dataclass(frozen=True)
class EmbeddingUsageEvent:
    provider: str
    model: str
    operation: EmbeddingInputType
    input_count: int
    input_tokens: int | None
    latency_ms: float
    status: Literal["success", "error"]
    is_estimated: bool = False

@dataclass(frozen=True)
class EmbeddedChunk:
    chunk_id: str
    vector: list[float]
    model: str
    dimension: int
    provider: str = "unknown"
