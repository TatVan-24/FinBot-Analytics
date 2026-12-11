from typing import Sequence

from rag.chunking.schemas import Chunk
from rag.embedding.service import EmbeddingService
from rag.embedding.schemas import EmbeddedChunk
from rag.indexing.store import SQLiteIndexStore


class IndexingService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        store: SQLiteIndexStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.store = store

    def index_chunks(
        self,
        chunks: Sequence[Chunk],
    ) -> list[EmbeddedChunk]:
        if not chunks:
            raise ValueError("chunks must not be empty")

        embedded_chunks = self.embedding_service.embed_chunks(chunks)

        self.store.upsert_many(chunks, embedded_chunks)

        return embedded_chunks