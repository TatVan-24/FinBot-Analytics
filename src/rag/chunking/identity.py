
import hashlib
import json


def generate_chunk_id(
    document_id: str,
    chunk_index: int,
    text: str,
) -> str:
    if not isinstance(document_id, str) or not document_id:
        raise ValueError("document_id cannot be empty.")

    if chunk_index < 1:
        raise ValueError("chunk_index must start from 1.")

    if not isinstance(text, str) or not text:
        raise ValueError("chunk text cannot be empty.")

    payload = {
        "document_id": document_id,
        "chunk_index": chunk_index,
        "text": text,
    }

    canonical_payload = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return hashlib.sha256(
        canonical_payload.encode("utf-8")
    ).hexdigest()
