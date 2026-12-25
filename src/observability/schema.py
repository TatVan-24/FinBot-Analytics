from datetime import datetime, timezone


SCHEMA_VERSION = 1

COMMON_FIELDS = (
    "log_type",
    "request_id",
    "job_id",
    "session_id",
    "document_id",
    "user_hash",
    "worker_id",
    "job_type",
    "queue",
    "attempt",
    "stage",
    "duration_ms",
    "error_code",
    "error_type",
)


def build_record(*, service, level, event, **values):
    record = {
        "schema_version": SCHEMA_VERSION,
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "log_type": values.pop("log_type", service),
        "level": level,
        "service": service,
        "env": values.pop("env", None),
        "event": event,
    }

    for field in COMMON_FIELDS:
        if field == "log_type":
            continue
        record[field] = values.pop(field, None)

    record["fields"] = values
    return record
