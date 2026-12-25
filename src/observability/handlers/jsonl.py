import json
import logging

from observability.schema import build_record


class JsonlFormatter(logging.Formatter):
    def __init__(self, service, environment):
        super().__init__()
        self.service = service
        self.environment = environment

    def format(self, record):
        event = getattr(record, "event", "log")
        extra = {
            key: value
            for key, value in record.__dict__.items()
            if key not in (
                "name", "msg", "args", "levelname", "levelno", "pathname",
                "filename", "module", "exc_info", "exc_text", "stack_info",
                "lineno", "funcName", "created", "msecs", "relativeCreated",
                "thread", "threadName", "processName", "process",
                "message", "asctime", "event", "taskName",
            ) and not key.startswith("_")
        }

        if record.exc_info:
            extra["exception"] = self.formatException(record.exc_info)

        if record.getMessage():
            extra.setdefault("message", record.getMessage())

        payload = build_record(
            service=self.service,
            level=record.levelname,
            event=event,
            env=self.environment,
            **extra,
        )
        return json.dumps(payload, ensure_ascii=False, default=str)

