import logging
import signal
import threading
from typing import Optional

logger = logging.getLogger(__name__)

class GracefulShutdown:
    def __init__(self) -> None:
        self._draining = False
        self._current_job_lock = threading.Lock()
        self._current_job_done = threading.Condition(self._current_job_lock)
        self._current_job_id: Optional[str] = None

    def install_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

    def _handle_signal(self, signum: int, frame) -> None:
        logger.info(
            "event=shutdown_signal_received "
            "signal=%s state=DRAINING",
            signum,
        )
        with self._current_job_lock:
            self._draining = True

    def on_job_start(self, job_id: str) -> None:
        with self._current_job_lock:
            self._current_job_id = job_id

    def on_job_done(self, job_id: str) -> None:
        with self._current_job_done:
            if self._current_job_id == job_id:
                self._current_job_id = None
                self._current_job_done.notify_all()

    def wait_for_current_job(self, timeout: Optional[float] = None) -> bool:
        with self._current_job_done:
            return self._current_job_done.wait_for(
                lambda: self._current_job_id is None,
                timeout=timeout
            )

    @property
    def is_draining(self) -> bool:
        return self._draining