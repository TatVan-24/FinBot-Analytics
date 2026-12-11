
import time
from typing import Any, Sequence

import httpx

from rag.embedding.config import (
    EmbeddingSettings,
    get_embedding_settings,
)
from rag.embedding.schemas import (
    EmbeddingInputType,
    EmbeddingResponse,
    EmbeddingUsage,
)


class EmbeddingProviderError(RuntimeError):
    """Raised when an embedding provider request fails."""


class NvidiaEmbeddingProvider:
    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        settings: EmbeddingSettings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_embedding_settings()
        self._owns_client = client is None

        self.client = client or httpx.Client(
            timeout=self.settings.timeout_seconds,
        )

    def embed(
        self,
        texts: Sequence[str],
        input_type: EmbeddingInputType,
    ) -> EmbeddingResponse:
        api_key = self.settings.api_key

        if api_key is None:
            raise EmbeddingProviderError(
                "NVIDIA API key is not configured"
            )

        if not self.settings.model_name:
            raise EmbeddingProviderError(
                "Embedding model name is not configured"
            )

        payload = {
            "model": self.settings.model_name,
            "input": list(texts),
            "input_type": (
                "passage" if input_type == "document" else "query"
            ),
            "encoding_format": "float",
        }

        raw_response = self._request(
            payload=payload,
            api_key=api_key.get_secret_value(),
        )

        return self._parse_response(raw_response)

    def _request(
        self,
        payload: dict[str, Any],
        api_key: str,
    ) -> dict[str, Any]:
        url = f"{self.settings.base_url.rstrip('/')}/embeddings"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        for attempt in range(self.settings.max_retries + 1):
            try:
                response = self.client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

                if (
                    response.status_code in self.RETRYABLE_STATUS_CODES
                    and attempt < self.settings.max_retries
                ):
                    time.sleep(min(2 ** attempt, 8))
                    continue

                response.raise_for_status()
                return response.json()

            except httpx.HTTPStatusError as exc:
                raise EmbeddingProviderError(
                    f"NVIDIA API returned HTTP {exc.response.status_code}"
                ) from exc

            except httpx.RequestError as exc:
                if attempt >= self.settings.max_retries:
                    raise EmbeddingProviderError(
                        "Unable to connect to NVIDIA API"
                    ) from exc

                time.sleep(min(2 ** attempt, 8))

            except ValueError as exc:
                raise EmbeddingProviderError(
                    "NVIDIA API returned invalid JSON"
                ) from exc

        raise EmbeddingProviderError("NVIDIA API request failed")

    def _parse_response(
        self,
        payload: dict[str, Any],
    ) -> EmbeddingResponse:
        try:
            data = payload["data"]

            if not isinstance(data, list) or not data:
                raise ValueError("Response data must be a non-empty list")

            indexed_embeddings = []

            for item in data:
                index = item["index"]
                vector = item["embedding"]

                if not isinstance(index, int) or not isinstance(vector, list):
                    raise ValueError("Invalid embedding item")

                indexed_embeddings.append((index, vector))

            indexed_embeddings.sort(key=lambda item: item[0])

            indices = [index for index, _ in indexed_embeddings]

            if indices != list(range(len(indices))):
                raise ValueError("Embedding indices are missing or duplicated")

            embeddings = [
                vector for _, vector in indexed_embeddings
            ]

            dimension = len(embeddings[0])

            usage_data = payload.get("usage")
            usage = None

            if usage_data is not None:
                usage = EmbeddingUsage(
                    input_tokens=usage_data.get("prompt_tokens"),
                    total_tokens=usage_data.get("total_tokens"),
                    is_estimated=False,
                )

            return EmbeddingResponse(
                provider="nvidia",
                model=payload.get("model") or self.settings.model_name,
                dimension=dimension,
                embeddings=embeddings,
                usage=usage,
            )

        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise EmbeddingProviderError(
                "NVIDIA API returned an invalid embedding response"
            ) from exc

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
