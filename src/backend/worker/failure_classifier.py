
from enum import Enum
import sqlite3

import httpx

from rag.embedding.nvidia_provider import EmbeddingProviderError
from rag.ingestion.parsers.text_parser import TextParseError


class ErrorCategory(str, Enum):
    PERMANENT = "PERMANENT"
    TRANSIENT = "TRANSIENT"
    UNEXPECTED = "UNEXPECTED"
    INFRASTRUCTURE = "INFRASTRUCTURE"
    CLAIM_LOST = "CLAIM_LOST"


def classify_exception(error: Exception) -> ErrorCategory:
    """Classify an exception using its type and chained causes."""

    if isinstance(error, TextParseError):
        return ErrorCategory.PERMANENT

    current_error: BaseException | None = error
    visited: set[int] = set()

    while current_error is not None and id(current_error) not in visited:
        visited.add(id(current_error))

        if isinstance(current_error, httpx.RequestError):
            return ErrorCategory.TRANSIENT

        if isinstance(current_error, httpx.HTTPStatusError):
            if current_error.response.status_code in (
                httpx.codes.TOO_MANY_REQUESTS,
                httpx.codes.INTERNAL_SERVER_ERROR,
                httpx.codes.BAD_GATEWAY,
                httpx.codes.SERVICE_UNAVAILABLE,
                httpx.codes.GATEWAY_TIMEOUT,
            ):
                return ErrorCategory.TRANSIENT

        current_error = (
            current_error.__cause__ or current_error.__context__
        )

    if isinstance(error, (sqlite3.Error, OSError)):
        return ErrorCategory.INFRASTRUCTURE

    if isinstance(error, EmbeddingProviderError):
        return ErrorCategory.UNEXPECTED

    return ErrorCategory.UNEXPECTED
