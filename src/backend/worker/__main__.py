
import logging

from core.config import get_settings
from core.logging import setup_logging
from worker.runtime import IngestionWorker


if __name__ == "__main__":
    setup_logging(service="worker")
    logger = logging.getLogger(__name__)

    logger.info("event=worker_startup")

    try:
        settings = get_settings()
        worker_id = settings.ingestion_worker_id

        if not worker_id:
            logger.error(
                "event=worker_startup_failed "
                "reason=missing_worker_id"
            )
            raise RuntimeError(
                "INGESTION_WORKER_ID must be configured before starting the worker."
            )

        logger.info(
            "event=worker_config_validated worker_id=%s",
            worker_id,
        )

        worker = IngestionWorker(worker_id=worker_id)
        worker.run_forever()

    except KeyboardInterrupt:
        logger.info("event=worker_keyboard_interrupt")

    except Exception:
        logger.exception("event=worker_startup_or_runtime_failed")
        raise

