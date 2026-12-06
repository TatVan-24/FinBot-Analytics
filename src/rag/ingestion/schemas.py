
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ParsedBlock:
    schema_version: str
    document_id: str
    block_id: str
    source_type: str
    block_index: int
    source_order: int
    block_type: str
    text: str
    heading_path: list[dict[str, Any]] = field(default_factory=list)
    locator: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
