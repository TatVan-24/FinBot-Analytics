from dataclasses import dataclass
from pathlib import Path

from core.config import BACKEND_DIR


REPO_ROOT = BACKEND_DIR.parents[1]


@dataclass(frozen=True)
class ObservabilityConfig:
    enabled: bool
    level: str
    console_enabled: bool
    file_enabled: bool
    log_dir: Path
    environment: str
    hash_key: str

    @classmethod
    def from_settings(cls, settings):
        log_dir = Path(settings.observability_log_dir)
        if not log_dir.is_absolute():
            log_dir = REPO_ROOT / log_dir

        return cls(
            enabled=settings.observability_enabled,
            level=settings.observability_log_level.upper(),
            console_enabled=settings.observability_console_enabled,
            file_enabled=settings.observability_file_enabled,
            log_dir=log_dir,
            environment=settings.environment,
            hash_key=settings.observability_hash_key,
        )
