import logging
from datetime import datetime

from observability.config import ObservabilityConfig
from observability.handlers.jsonl import JsonlFormatter


_HANDLER_MARKER = "_finbot_observability_handler"


def setup_logging(service="backend", settings=None):
    if settings is None:
        from core.config import get_settings
        settings = get_settings()

    config = ObservabilityConfig.from_settings(settings)

    if not config.enabled:
        return

    root = logging.getLogger()
    root.setLevel(getattr(logging, config.level, logging.INFO))

    # Remove only handlers owned by this integration.
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)
            handler.close()

    formatter = JsonlFormatter(service, config.environment)

    if config.console_enabled:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        setattr(console, _HANDLER_MARKER, True)
        root.addHandler(console)

    if config.file_enabled:
        service_dir = config.log_dir / service
        service_dir.mkdir(parents=True, exist_ok=True)

        date = datetime.now().strftime("%Y-%m-%d")
        log_file = service_dir / f"{service}-{date}.jsonl"

        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        setattr(file_handler, _HANDLER_MARKER, True)
        root.addHandler(file_handler)
