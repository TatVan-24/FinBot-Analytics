from observability.logger import setup_logging as setup_observability_logging


def setup_logging(service: str = "backend") -> None:
    setup_observability_logging(service=service)
