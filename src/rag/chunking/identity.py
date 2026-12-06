
import hashlib


def generate_chunk_id(
    document_id: str,
    chunk_index: int,
    text: str,
) -> str:
    if not document_id:
        raise ValueError("document_id cannot be empty.")

    if chunk_index < 1:
        raise ValueError("chunk_index must start from 1.")

    if not text:
        raise ValueError("chunk text cannot be empty.")

    payload = f"{document_id}:{chunk_index}:{text}"

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
