
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RetrievalResult:
    chunk_id: str
    document_id: str
    chunk_index: int
    score: float
    metadata: dict[str, Any]
