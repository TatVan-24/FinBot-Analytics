
from dataclasses import dataclass


@dataclass(frozen=True)
class ChunkingConfig:
    max_tokens: int = 512
    overlap_tokens: int = 100
    strategy: str = "structure_aware"
    encoding_name: str = "cl100k_base"

    def __post_init__(self):
        if (
            not isinstance(self.max_tokens, int)
            or isinstance(self.max_tokens, bool)
            or self.max_tokens < 1
        ):
            raise ValueError("max_tokens must be a positive integer.")

        if (
            not isinstance(self.overlap_tokens, int)
            or isinstance(self.overlap_tokens, bool)
            or self.overlap_tokens < 0
        ):
            raise ValueError("overlap_tokens must be a non-negative integer.")

        if self.overlap_tokens >= self.max_tokens:
            raise ValueError(
                "overlap_tokens must be smaller than max_tokens."
            )

        if self.strategy != "structure_aware":
            raise ValueError(
                f"Unsupported chunking strategy: {self.strategy}"
            )

        if not isinstance(self.encoding_name, str) or not self.encoding_name.strip():
            raise ValueError("encoding_name cannot be empty.")
