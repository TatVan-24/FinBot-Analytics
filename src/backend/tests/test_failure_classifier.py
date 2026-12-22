import sqlite3

import httpx
import pytest

from rag.embedding.nvidia_provider import EmbeddingProviderError
from rag.ingestion.parsers.text_parser import TextParseError
from worker.failure_classifier import ErrorCategory, classify_exception


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            TextParseError("EMPTY_FILE", "File is empty."),
            ErrorCategory.PERMANENT,
        ),
        (sqlite3.OperationalError("database is locked"), ErrorCategory.INFRASTRUCTURE),
        (OSError("storage unavailable"), ErrorCategory.INFRASTRUCTURE),
        (ValueError("unexpected value"), ErrorCategory.UNEXPECTED),
        (
            EmbeddingProviderError("API key is not configured"),
            ErrorCategory.UNEXPECTED,
        ),
    ],
)
def test_classify_direct_exceptions(error, expected):
    assert classify_exception(error) == expected


@pytest.mark.parametrize(
    "status_code",
    [429, 500, 502, 503, 504],
)
def test_classify_retryable_http_error_inside_provider_error(status_code):
    request = httpx.Request("POST", "https://example.com/embeddings")
    response = httpx.Response(status_code, request=request)
    http_error = httpx.HTTPStatusError(
        "Provider request failed",
        request=request,
        response=response,
    )
    error = EmbeddingProviderError("Provider request failed")
    error.__cause__ = http_error

    assert classify_exception(error) == ErrorCategory.TRANSIENT


@pytest.mark.parametrize(
    "status_code",
    [400, 401, 403, 404, 422],
)
def test_classify_non_retryable_http_error_as_unexpected(status_code):
    request = httpx.Request("POST", "https://example.com/embeddings")
    response = httpx.Response(status_code, request=request)
    http_error = httpx.HTTPStatusError(
        "Provider request failed",
        request=request,
        response=response,
    )
    error = EmbeddingProviderError("Provider request failed")
    error.__cause__ = http_error

    assert classify_exception(error) == ErrorCategory.UNEXPECTED


def test_classify_request_error_inside_provider_error_as_transient():
    request_error = httpx.ConnectError(
        "Connection failed",
        request=httpx.Request("POST", "https://example.com/embeddings"),
    )
    error = EmbeddingProviderError("Unable to connect")
    error.__cause__ = request_error

    assert classify_exception(error) == ErrorCategory.TRANSIENT


def test_classify_generic_value_error_as_unexpected():
    # ValueError alone must not be treated as a permanent document error.
    assert classify_exception(ValueError("invalid value")) == ErrorCategory.UNEXPECTED