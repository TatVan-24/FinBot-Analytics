
import hashlib
import json
from typing import Any


def generate_block_id(
    document_id: str,
    content: str,
    locator: dict[str, Any],
) -> str:
    if not document_id:
        raise ValueError("document_id cannot be empty.")

    if not content:
        raise ValueError("content cannot be empty.")

    payload = {
        "document_id": document_id,
        "content": content,
        "locator": locator,
    }

    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
