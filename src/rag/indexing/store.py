
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence
from dataclasses import dataclass
from rag.chunking.schemas import Chunk
from rag.embedding.schemas import EmbeddedChunk
from rag.retrieval.schemas import RetrievalResult
from rag.indexing.generation import (
    GenerationNotFoundError,
    GenerationNotSealedError,
    GenerationRepository,
)
from rag.indexing.authorization import AuthorizationMirror
from shared.database_paths import get_runtime_paths

DEFAULT_INDEX_DB = get_runtime_paths().rag_database

@dataclass(frozen=True)
class CopyGenerationResult:
    copied_count: int
    skipped_count: int
    conflict_ids: tuple[str, ...]

class SQLiteIndexStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_INDEX_DB
        self.initialize()
        self.authorization_mirror = AuthorizationMirror(self.db_path)
        self.generations = GenerationRepository(self.db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @staticmethod
    def _validate_generation_id(generation_id: str) -> None:
        if not isinstance(generation_id, str) or not generation_id.strip():
            raise ValueError("generation_id must not be empty")

    def initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")

            connection.execute("""
                CREATE TABLE IF NOT EXISTS indexed_chunks (
                    generation_id TEXT NOT NULL,
                    chunk_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    vector_json TEXT NOT NULL,
                    model TEXT NOT NULL,
                    dimension INTEGER NOT NULL CHECK (dimension > 0),
                    metadata_json TEXT NOT NULL,
                    indexed_at TEXT NOT NULL,
                    PRIMARY KEY (generation_id, chunk_id)
                )
            """)

            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(indexed_chunks)"
                ).fetchall()
            }

            if "generation_id" not in columns:
                raise RuntimeError(
                    "Legacy index schema detected. "
                    "Generation-aware index schema is required."
                )

            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_indexed_chunks_generation_document
                ON indexed_chunks(
                    generation_id,
                    document_id,
                    chunk_index
                )
            """)

            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def upsert_many(
        self,
        chunks: Sequence[Chunk],
        embedded_chunks: Sequence[EmbeddedChunk],
        *,
        generation_id: str,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
    ) -> None:
        self._validate_generation_id(generation_id)

        if len(chunks) != len(embedded_chunks):
            raise ValueError("chunk and embedding counts do not match")

        rows = []
        indexed_at = datetime.now(timezone.utc).isoformat()

        for chunk, embedded in zip(chunks, embedded_chunks, strict=True):
            if chunk.chunk_id != embedded.chunk_id:
                raise ValueError("chunk_id does not match embedding")

            if embedded.dimension != len(embedded.vector):
                raise ValueError("embedding dimension does not match vector")

            metadata = {
                "schema_version": chunk.schema_version,
                "char_count": chunk.char_count,
                "token_count": chunk.token_count,
                "source_type": chunk.source_type,
                "source_block_ids": chunk.source_block_ids,
                "page_numbers": chunk.page_numbers,
                "heading_context": chunk.heading_context,
                "block_types": chunk.block_types,
                "chunker_strategy": chunk.chunker_strategy,
                "chunker_config": chunk.chunker_config,
            }

            rows.append((
                generation_id,
                chunk.chunk_id,
                chunk.document_id,
                chunk.chunk_index,
                json.dumps(embedded.vector),
                embedded.model,
                embedded.dimension,
                json.dumps(metadata),
                indexed_at,
            ))

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")

            generation = connection.execute(
                """
                SELECT status
                FROM index_generations
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()

            if generation is None:
                raise GenerationNotFoundError(
                    f"generation not found: {generation_id}"
                )

            if generation[0] != "OPEN":
                raise ValueError(
                    f"generation is not open for indexing: {generation_id}"
                )

            authorization = connection.execute(
                """
                SELECT
                    owner_id,
                    claim_generation,
                    claim_id,
                    lease_expires_at,
                    revoked_at
                FROM rag_authorizations
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()

            if authorization is None:
                raise PermissionError("No RAG authorization exists for this job.")

            (
                authorized_owner_id,
                authorized_generation,
                authorized_claim_id,
                authorized_lease_expires_at,
                revoked_at,
            ) = authorization

            if (
                authorized_owner_id != owner_id
                or authorized_generation != claim_generation
                or authorized_claim_id != claim_id
            ):
                raise PermissionError("Worker claim does not match RAG authorization.")

            if revoked_at is not None:
                raise PermissionError("Worker claim has been revoked.")

            lease_expiry = datetime.fromisoformat(authorized_lease_expires_at)
            if lease_expiry.tzinfo is None:
                raise ValueError("Authorization lease timestamp must include timezone.")

            if lease_expiry <= datetime.now(timezone.utc):
                raise PermissionError("Worker claim lease has expired.")

            connection.executemany("""
                INSERT INTO indexed_chunks (
                    generation_id, chunk_id, document_id, chunk_index,
                    vector_json, model, dimension, metadata_json, indexed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(generation_id, chunk_id) DO UPDATE SET
                    document_id = excluded.document_id,
                    chunk_index = excluded.chunk_index,
                    vector_json = excluded.vector_json,
                    model = excluded.model,
                    dimension = excluded.dimension,
                    metadata_json = excluded.metadata_json,
                    indexed_at = excluded.indexed_at
            """, rows)

            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def search(
        self,
        query_vector: Sequence[float],
        document_ids: Sequence[str],
        model: str,
        dimension: int,
        *,
        generation_id: str,
        top_k: int = 10,
    ) -> list[RetrievalResult]:
        self._validate_generation_id(generation_id)

        if top_k <= 0:
            raise ValueError("top_k must be positive")

        if not model or not model.strip():
            raise ValueError("model must not be empty")

        if dimension <= 0:
            raise ValueError("dimension must be positive")

        generation = self.generations.get_generation(generation_id)
        if generation is None:
            raise GenerationNotFoundError(
                f"generation not found: {generation_id}"
            )

        if generation["status"] != "SEALED":
            raise GenerationNotSealedError(
                f"generation is not sealed: {generation_id}"
            )

        if not document_ids:
            return []

        if any(
            not isinstance(document_id, str) or not document_id.strip()
            for document_id in document_ids
        ):
            raise ValueError("document_ids must contain non-empty strings")

        if len(query_vector) != dimension:
            raise ValueError("query vector dimension does not match")

        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in query_vector
        ):
            raise ValueError("query vector contains invalid values")

        query_norm = math.sqrt(
            math.fsum(value * value for value in query_vector)
        )

        if query_norm == 0:
            raise ValueError("query vector must not be zero")

        unique_document_ids = list(dict.fromkeys(document_ids))

        connection = self._connect()
        connection.row_factory = sqlite3.Row

        results: list[RetrievalResult] = []

        try:
            # 900 document IDs + generation/model/dimension = 903 variables.
            batch_size = 900

            for start in range(0, len(unique_document_ids), batch_size):
                batch_ids = unique_document_ids[start:start + batch_size]
                placeholders = ",".join("?" for _ in batch_ids)

                rows = connection.execute(
                    f"""
                    SELECT
                        chunk_id,
                        document_id,
                        chunk_index,
                        vector_json,
                        metadata_json
                    FROM indexed_chunks
                    WHERE generation_id = ?
                      AND document_id IN ({placeholders})
                      AND model = ?
                      AND dimension = ?
                    """,
                    (
                        generation_id,
                        *batch_ids,
                        model,
                        dimension,
                    ),
                ).fetchall()

                for row in rows:
                    vector = json.loads(row["vector_json"])

                    if len(vector) != dimension:
                        raise ValueError(
                            f"stored vector has invalid dimension: "
                            f"{row['chunk_id']}"
                        )

                    if not all(
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                        and math.isfinite(value)
                        for value in vector
                    ):
                        raise ValueError(
                            f"stored vector contains invalid values: "
                            f"{row['chunk_id']}"
                        )

                    vector_norm = math.sqrt(
                        math.fsum(value * value for value in vector)
                    )

                    if vector_norm == 0:
                        raise ValueError(
                            f"stored vector must not be zero: "
                            f"{row['chunk_id']}"
                        )

                    dot_product = math.fsum(
                        query_value * vector_value
                        for query_value, vector_value
                        in zip(query_vector, vector, strict=True)
                    )

                    score = dot_product / (query_norm * vector_norm)

                    results.append(
                        RetrievalResult(
                            chunk_id=row["chunk_id"],
                            document_id=row["document_id"],
                            chunk_index=row["chunk_index"],
                            score=score,
                            metadata=json.loads(row["metadata_json"]),
                        )
                    )

            results.sort(key=lambda item: (-item.score, item.chunk_id))
            return results[:top_k]

        finally:
            connection.close()

    def get(self, generation_id: str, chunk_id: str) -> dict | None:
        self._validate_generation_id(generation_id)

        connection = self._connect()
        connection.row_factory = sqlite3.Row

        try:
            row = connection.execute(
                """
                SELECT *
                FROM indexed_chunks
                WHERE generation_id = ? AND chunk_id = ?
                """,
                (generation_id, chunk_id),
            ).fetchone()

            if row is None:
                return None

            result = dict(row)
            result["vector"] = json.loads(result.pop("vector_json"))
            result["metadata"] = json.loads(result.pop("metadata_json"))
            return result
        finally:
            connection.close()


    def delete_by_document(self, document_id: str) -> int:
        """Purge a document's vectors from every generation idempotently."""
        if not isinstance(document_id, str) or not document_id.strip():
            raise ValueError("document_id must not be empty")

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "DELETE FROM indexed_chunks WHERE document_id = ?",
                (document_id,),
            )
            deleted = cursor.rowcount
            connection.commit()
            return deleted
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def count(self, generation_id: str) -> int:
        self._validate_generation_id(generation_id)

        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT COUNT(*)
                FROM indexed_chunks
                WHERE generation_id = ?
                """,
                (generation_id,),
            ).fetchone()
            return row[0]
        finally:
            connection.close()

    def copy_generation(
        self,
        source_generation_id: str,
        target_generation_id: str,
    ) -> CopyGenerationResult:
        """Copy every vector row from a sealed source to an open target.

        Both generations must exist and share the same compatibility
        descriptor. Existing target rows with identical payload are
        skipped. Existing target rows with different payload are
        reported as conflicts and the whole copy is rolled back.
        """
        self._validate_generation_id(source_generation_id)
        self._validate_generation_id(target_generation_id)

        if source_generation_id == target_generation_id:
            raise ValueError(
                "source_generation_id and target_generation_id must differ"
            )

        source = self.generations.get_generation(source_generation_id)
        if source is None:
            raise GenerationNotFoundError(
                f"source generation not found: {source_generation_id}"
            )
        if source["status"] != "SEALED":
            raise ValueError(
                f"source generation is not sealed: {source_generation_id}"
            )

        target = self.generations.get_generation(target_generation_id)
        if target is None:
            raise GenerationNotFoundError(
                f"target generation not found: {target_generation_id}"
            )
        if target["status"] != "OPEN":
            raise ValueError(
                f"target generation is not open: {target_generation_id}"
            )

        if source["compatibility"] != target["compatibility"]:
            raise ValueError(
                "generation compatibility descriptors do not match"
            )

        connection = self._connect()
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("BEGIN IMMEDIATE")

            source_rows = connection.execute(
                """
                SELECT
                    chunk_id,
                    document_id,
                    chunk_index,
                    vector_json,
                    model,
                    dimension,
                    metadata_json,
                    indexed_at
                FROM indexed_chunks
                WHERE generation_id = ?
                """,
                (source_generation_id,),
            ).fetchall()

            if not source_rows:
                connection.commit()
                return CopyGenerationResult(
                    copied_count=0,
                    skipped_count=0,
                    conflict_ids=(),
                )

            conflict_ids: list[str] = []
            to_insert: list[tuple] = []
            skipped = 0

            for row in source_rows:
                chunk_id = row["chunk_id"]
                existing = connection.execute(
                    """
                    SELECT
                        document_id,
                        chunk_index,
                        vector_json,
                        model,
                        dimension,
                        metadata_json,
                        indexed_at
                    FROM indexed_chunks
                    WHERE generation_id = ? AND chunk_id = ?
                    """,
                    (target_generation_id, chunk_id),
                ).fetchone()

                source_payload = (
                    row["document_id"],
                    row["chunk_index"],
                    row["vector_json"],
                    row["model"],
                    row["dimension"],
                    row["metadata_json"],
                )

                if existing is not None:
                    existing_payload = (
                        existing["document_id"],
                        existing["chunk_index"],
                        existing["vector_json"],
                        existing["model"],
                        existing["dimension"],
                        existing["metadata_json"],
                    )
                    if existing_payload == source_payload:
                        skipped += 1
                        continue
                    conflict_ids.append(chunk_id)
                    continue

                to_insert.append(
                    (
                        target_generation_id,
                        chunk_id,
                        row["document_id"],
                        row["chunk_index"],
                        row["vector_json"],
                        row["model"],
                        row["dimension"],
                        row["metadata_json"],
                        row["indexed_at"],
                    )
                )

            if conflict_ids:
                connection.rollback()
                return CopyGenerationResult(
                    copied_count=0,
                    skipped_count=skipped,
                    conflict_ids=tuple(conflict_ids),
                )

            if to_insert:
                connection.executemany(
                    """
                    INSERT INTO indexed_chunks (
                        generation_id,
                        chunk_id,
                        document_id,
                        chunk_index,
                        vector_json,
                        model,
                        dimension,
                        metadata_json,
                        indexed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    to_insert,
                )

            connection.commit()
            return CopyGenerationResult(
                copied_count=len(to_insert),
                skipped_count=skipped,
                conflict_ids=(),
            )

        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()