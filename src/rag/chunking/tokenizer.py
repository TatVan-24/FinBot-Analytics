
from typing import Protocol, Sequence


class TokenCounter(Protocol):
    """Tokenizer interface used by chunking strategies."""

    def encode(self, text: str) -> list[int]:
        ...

    def decode(self, token_ids: Sequence[int]) -> str:
        ...

    def count_tokens(self, text: str) -> int:
        ...


class TiktokenCounter:
    """Tiktoken implementation of TokenCounter."""

    def __init__(self, encoding_name: str = "cl100k_base"):
        if not encoding_name:
            raise ValueError("encoding_name cannot be empty.")

        try:
            import tiktoken
        except ImportError as exc:
            raise RuntimeError(
                "tiktoken is required. Install it with: pip install tiktoken"
            ) from exc

        try:
            self._encoding = tiktoken.get_encoding(encoding_name)
        except ValueError as exc:
            raise ValueError(
                f"Unknown tiktoken encoding: {encoding_name}"
            ) from exc

        self.encoding_name = encoding_name

    def encode(self, text: str) -> list[int]:
        if not isinstance(text, str):
            raise TypeError("text must be a string.")

        return self._encoding.encode(
            text,
            disallowed_special=(),
        )

    def decode(self, token_ids: Sequence[int]) -> str:
        return self._encoding.decode(list(token_ids))

    def count_tokens(self, text: str) -> int:
        return len(self.encode(text))


def create_default_token_counter() -> TokenCounter:
    return TiktokenCounter(encoding_name="cl100k_base")


# Backward compatibility with the previous function API.
def count_tokens(
    text: str,
    encoding_name: str = "cl100k_base",
) -> int:
    return TiktokenCounter(encoding_name).count_tokens(text)
