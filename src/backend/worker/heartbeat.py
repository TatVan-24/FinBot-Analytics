import logging
import threading
import time
from typing import Callable

from core.config import get_settings
from observability import log_event
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.document_write_contracts import DocumentWriteStatus

logger = logging.getLogger(__name__)

class HeartbeatThread(threading.Thread):
    def __init__(
        self,
        job_repo: IngestionJobRepository,
        job_id: str,
        owner_id: str,
        claim_generation: int,
        claim_id: str,
        on_claim_lost: Callable[[], None],
    ) -> None:
        super().__init__(daemon=True, name=f"Heartbeat-{job_id}")
        self.job_repo = job_repo
        self.job_id = job_id
        self.owner_id = owner_id
        self.claim_generation = claim_generation
        self.claim_id = claim_id
        self.on_claim_lost = on_claim_lost
        
        self._stop_event = threading.Event()
        self._lost_event = threading.Event()
        
        settings = get_settings()
        self.interval = settings.ingestion_heartbeat_interval_seconds

    def run(self) -> None:
        while not self._stop_event.is_set():
            if self._stop_event.wait(self.interval):
                break
                
            try:
                result = self.job_repo.heartbeat(
                    job_id=self.job_id,
                    owner_id=self.owner_id,
                    claim_generation=self.claim_generation,
                    claim_id=self.claim_id,
                )
                
                if result.status == DocumentWriteStatus.INVALID_TRANSITION:
                    logger.warning(
                        "event=heartbeat_claim_lost "
                        "job_id=%s claim_generation=%s claim_id=%s",
                        self.job_id,
                        self.claim_generation,
                        self.claim_id,
                    )
                    self._lost_event.set()
                    self.on_claim_lost()
                    break
                    
            except Exception as error:
                log_event(
                    logger, logging.WARNING, "lease.renewal_failed",
                    job_id=self.job_id, error_type=type(error).__name__,
                )
                logger.exception(
                    "event=heartbeat_error "
                    "job_id=%s claim_generation=%s claim_id=%s",
                    self.job_id,
                    self.claim_generation,
                    self.claim_id,
                )

    def stop(self) -> None:
        self._stop_event.set()

    @property
    def is_lost(self) -> bool:
        return self._lost_event.is_set()