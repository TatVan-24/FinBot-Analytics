"""Structured logging helpers shared by backend, worker, and RAG."""

import logging


def log_event(logger: logging.Logger, level: int, event: str, **fields) -> None:
    """Emit a structured event without placing source content in the message.

    Metadata is flattened into LogRecord.extra so the configured
    observability.handlers.jsonl.JsonlFormatter can apply the canonical schema.
    """
    logger.log(
        level,
        "",
        extra={"event": event, **fields},
    )


__all__ = ["log_event"]
