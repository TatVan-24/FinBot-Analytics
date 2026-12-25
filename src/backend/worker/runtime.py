
import logging
import time
from typing import Any

from core.config import get_settings
from repositories.chunk_repository import ChunkRepository
from repositories.ingestion_batch_repository import IngestionBatchRepository
from repositories.document_write_contracts import (
    DocumentWriteStatus,
    RepositoryReason,
)
from repositories.ingestion_job_repository import IngestionJobRepository
from repositories.rag_namespace_repository import RagNamespaceRepository
from services.ingestion_stage1_service import Stage1IngestionService
from services.ingestion_stage2_service import Stage2IngestionService
from worker.failure_classifier import ErrorCategory, classify_exception
from worker.heartbeat import HeartbeatThread
from worker.shutdown import GracefulShutdown
from repositories.ingestion_authorization_outbox_repository import (
    IngestionAuthorizationOutboxRepository,
)
from worker.authorization_sync import IngestionAuthorizationOutboxConsumer
from services.ingestion_batch_finalizer import (
        IngestionBatchFinalizer,
)
from rag.embedding.factory import create_embedding_service

logger = logging.getLogger(__name__)
def _claim_context(worker_id: str, job: dict[str, Any]) -> str:
    return (
        f"worker_id={worker_id} "
        f"job_id={job['id']} "
        f"claim_generation={job['claim_generation']} "
        f"claim_id={job['claim_id']} "
        f"attempt={job.get('attempt', 0)}"
    )

class IngestionWorker:
    def __init__(self, worker_id: str) -> None:
        if not worker_id or not worker_id.strip():
            raise ValueError("worker_id must be a non-empty string.")

        self.worker_id = worker_id
        self.settings = get_settings()
        self.job_repo = IngestionJobRepository()
        self.chunk_repo = ChunkRepository()     
        self.stage1_service = Stage1IngestionService()

        self.namespace_repo = RagNamespaceRepository()
        namespace_data = self.namespace_repo.ensure_default_namespace()
        self.namespace = namespace_data["name"]

        from rag.indexing.service import IndexingService
        from rag.indexing.store import SQLiteIndexStore

        embedding_service = create_embedding_service()

        index_store = SQLiteIndexStore()

        self.stage2_service = Stage2IngestionService(
            chunk_repo=self.chunk_repo,
            namespace_repo=self.namespace_repo,
            embedding_service=embedding_service,
            indexing_service=IndexingService(
                embedding_service=embedding_service,
                store=index_store,
            ),
        )

        self.authorization_consumer = (
            IngestionAuthorizationOutboxConsumer(
                outbox_repo=IngestionAuthorizationOutboxRepository(),
                authorization_mirror=index_store.authorization_mirror,
            )
        )

        self.shutdown = GracefulShutdown()
        self.shutdown.install_signal_handlers()

    def run_forever(self) -> None:
        logger.info(
            "Ingestion Worker %s started. Waiting for jobs...",
            self.worker_id,
        )
        poll_interval = self.settings.ingestion_worker_poll_interval_seconds

        next_recovery_at = 0.0

        while not self.shutdown.is_draining:
            if time.monotonic() >= next_recovery_at:
                self._recover()
                next_recovery_at = (
                    time.monotonic()
                    + self.settings.ingestion_heartbeat_interval_seconds
                )

            try:
                claim_result = self.job_repo.claim_next_job()

                if (
                    claim_result.status == DocumentWriteStatus.UPDATED
                    and claim_result.data is not None
                ):
                    job = claim_result.data

                    logger.info(
                        "event=job_claimed worker_id=%s job_id=%s "
                        "document_id=%s claim_generation=%s claim_id=%s attempt=%s",
                        self.worker_id,
                        job["id"],
                        job["document_id"],
                        job["claim_generation"],
                        job["claim_id"],
                        job.get("attempt", 0),
                    )

                    self._process_job(job)

                elif claim_result.status == DocumentWriteStatus.JOB_NOT_FOUND:
                    time.sleep(poll_interval)

                else:
                    logger.warning(
                        "Worker could not claim a job: %s",
                        claim_result.status,
                    )
                    time.sleep(poll_interval)

            except Exception:
                logger.exception("Worker loop error.")
                time.sleep(poll_interval)

        drain_completed = self.shutdown.wait_for_current_job(
            timeout=self.settings.ingestion_worker_drain_timeout_seconds
        )

        if drain_completed:
            logger.info("Worker shutdown complete.")
        else:
            logger.warning(
                "Worker shutdown drain timed out after %.2f seconds. "
                "Current job may still be running.",
                self.settings.ingestion_worker_drain_timeout_seconds,
            )

    def _recover(self) -> None:
        """Reclaim expired claims and finish batches left unfinished."""
        try:
            for owner_id in self.job_repo.list_owners_with_expired_jobs():
                self.job_repo.reclaim_expired_jobs(owner_id)
        except Exception:
            logger.exception("Lease recovery failed.")

        try:
            for batch in IngestionBatchRepository().list_unfinished_batches():
                try:
                    self._finalize_batch_if_ready(
                        batch_id=batch["id"], owner_id=batch["owner_id"]
                    )
                except Exception:
                    logger.exception(
                        "Batch finalization retry failed for batch %s",
                        batch["id"],
                    )
        except Exception:
            logger.exception("Batch recovery failed.")

    def _process_job(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        job_started_at = time.perf_counter()
        context = _claim_context(self.worker_id, job)

        logger.info("event=job_processing_started %s", context)
        self.shutdown.on_job_start(job_id)

        claim_lost_flag = {"lost": False}

        def on_claim_lost() -> None:
            claim_lost_flag["lost"] = True

        heartbeat = HeartbeatThread(
            job_repo=self.job_repo,
            job_id=job_id,
            owner_id=job["owner_id"],
            claim_generation=job["claim_generation"],
            claim_id=job["claim_id"],
            on_claim_lost=on_claim_lost,
        )

        heartbeat.start()

        try:
            stage1_started_at = time.perf_counter()
            logger.info("event=stage_started stage=stage1 %s", context)
            stage1_result = self.stage1_service.process_claim(
                job_id=job_id,
                owner_id=job["owner_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
            )
            logger.info(
                "event=stage_completed stage=stage1 %s duration_seconds=%.3f status=%s",
                context,
                time.perf_counter() - stage1_started_at,
                stage1_result.status,
            )
            if claim_lost_flag["lost"]:
                logger.warning("Claim lost during Stage 1 for job %s.", job_id)
                return

            success_statuses = {
                DocumentWriteStatus.CREATED,
                DocumentWriteStatus.ALREADY_COMPLETED,
            }

            if stage1_result.status not in success_statuses:
                reason = stage1_result.reason

                if reason in {
                    RepositoryReason.CLAIM_EXPIRED,
                    RepositoryReason.CLAIM_MISMATCH,
                }:
                    claim_lost_flag["lost"] = True
                    logger.warning(
                        "Claim lost during Stage 1 for job %s: %s",
                        job_id,
                        reason,
                    )
                    return

                if stage1_result.status in {
                    DocumentWriteStatus.DOCUMENT_LOCKED,
                    DocumentWriteStatus.USER_DOCUMENTS_LOCKED,
                    DocumentWriteStatus.JOB_NOT_FOUND,
                }:
                    logger.warning(
                        "Stage 1 blocked for job %s: %s",
                        job_id,
                        stage1_result.status,
                    )
                    return

                category = (
                    ErrorCategory.PERMANENT
                    if reason in {
                        RepositoryReason.CHECKPOINT_CONFLICT,
                        RepositoryReason.INVALID_STATE,
                    }
                    or stage1_result.status
                    == DocumentWriteStatus.INVALID_INPUT
                    else ErrorCategory.UNEXPECTED
                )

                self._handle_failure(
                    job,
                    stage="stage1",
                    error_category=category,
                    error_message=str(stage1_result.status),
                    claim_lost_flag=claim_lost_flag,
                )
                return

            if claim_lost_flag["lost"]:
                logger.warning("Claim lost before Stage 2 for job %s.", job_id)
                return
            synced_events = self.authorization_consumer.drain()

            logger.info(
                "event=authorization_mirror_synced "
                "job_id=%s events=%s",
                job_id,
                synced_events,
            )

            # Revalidate the claim before starting Stage 2.
            validation = self.job_repo.validate_claim(
                job_id=job_id,
                owner_id=job["owner_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
            )

            if validation.status != DocumentWriteStatus.VALIDATED:
                if validation.reason in {
                    RepositoryReason.CLAIM_EXPIRED,
                    RepositoryReason.CLAIM_MISMATCH,
                }:
                    claim_lost_flag["lost"] = True

                logger.warning(
                    "Claim validation blocked Stage 2 for job %s: %s (%s)",
                    job_id,
                    validation.status,
                    validation.reason,
                )
                return
                
            stage2_started_at = time.perf_counter()
            logger.info("event=stage_started stage=stage2 %s", context)            
            self.stage2_service.process_stage2(
                document_id=job["document_id"],
                owner_id=job["owner_id"],
                job_id=job["id"],
                generation_id=job["generation_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
                # Apply lease renewals made while embedding was running.
                before_write=self.authorization_consumer.drain,
            )
            logger.info(
                "event=stage_completed stage=stage2 %s duration_seconds=%.3f",
                context,
                time.perf_counter() - stage2_started_at,
            )

            if claim_lost_flag["lost"]:
                logger.warning("Claim lost during Stage 2 for job %s.", job_id)
                return

            finalize_result = self.job_repo.finalize_ingestion_claim(
                job_id=job_id,
                owner_id=job["owner_id"],
                document_id=job["document_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
            )

            if finalize_result.status == DocumentWriteStatus.UPDATED:
                logger.info(
                    "event=job_completed outcome=success %s", context
                )

                batch_id = job.get("batch_id")
                if batch_id is not None:
                    try:
                        self._finalize_batch_if_ready(
                            batch_id=batch_id,
                            owner_id=job["owner_id"],
                        )
                    except Exception:
                        logger.exception(
                            "Batch finalization attempt failed for batch %s",
                            batch_id,
                        )
            else:
                logger.warning(
                    "event=job_finalize_rejected "
                    "Finalize rejected for job %s: %s (%s)",
                    job_id,
                    finalize_result.status,
                    context,
                )

        except Exception as error:
            category = classify_exception(error)

            if category == ErrorCategory.CLAIM_LOST:
                claim_lost_flag["lost"] = True
                logger.warning(
                    "Claim lost while processing job %s.",
                    job_id,
                    exc_info=True,
                )
                return

            logger.error(
                "event=stage_failed %s stage=processing category=%s error=%s",
                context,
                category.value,
                error,
                exc_info=True,
            )

            self._handle_failure(
                job,
                stage="processing",
                error_category=category,
                error_message=str(error),
                claim_lost_flag=claim_lost_flag,
            )

        finally:
            heartbeat.stop()
            heartbeat.join(
                timeout=self.settings.ingestion_worker_heartbeat_join_timeout_seconds
            )
            self.shutdown.on_job_done(job_id)
            logger.info(
                "event=job_processing_finished %s duration_seconds=%.3f",
                context,
                time.perf_counter() - job_started_at,
            )            

    def _handle_failure(
        self,
        job: dict[str, Any],
        stage: str,
        error_category: ErrorCategory,
        error_message: str,
        claim_lost_flag: dict[str, bool],
    ) -> None:
        job_id = job["id"]
        context = _claim_context(self.worker_id, job)

        if claim_lost_flag["lost"]:
            logger.warning(
                "Skipping terminal operation for lost claim on job %s.",
                job_id,
            )
            return

        if error_category == ErrorCategory.CLAIM_LOST:
            return

        if error_category == ErrorCategory.INFRASTRUCTURE:
            try:
                persisted_job = self.job_repo.get_by_id(
                    job_id=job_id,
                    owner_id=job["owner_id"],
                )
            except Exception:
                logger.exception(
                    "Infrastructure reconciliation failed for job %s. "
                    "Recovery will handle the unresolved claim.",
                    job_id,
                )
                return

            if persisted_job is None:
                logger.warning(
                    "Job %s no longer exists. No terminal operation attempted.",
                    job_id,
                )
                return

            same_claim = (
                persisted_job.get("status") == "running"
                and persisted_job.get("claim_generation")
                == job["claim_generation"]
                and persisted_job.get("claim_id") == job["claim_id"]
            )

            if not same_claim:
                logger.warning(
                    "Claim changed or job became terminal during "
                    "infrastructure reconciliation for job %s. "
                    "Persisted status=%s. No further write attempted.",
                    job_id,
                    persisted_job.get("status"),
                )
                return

            logger.warning(
                "Infrastructure failure left job %s running under the "
                "same claim. No terminal write attempted; Recovery "
                "will handle it after lease expiry.",
                job_id,
            )
            return

        attempt = job.get("attempt", 0)
        should_fail = (
            error_category
            in {ErrorCategory.PERMANENT, ErrorCategory.UNEXPECTED}
            or attempt >= self.settings.ingestion_max_attempts
        )

        if claim_lost_flag["lost"]:
            return

        if should_fail:
            result = self.job_repo.fail_ingestion_claim(
                job_id=job_id,
                owner_id=job["owner_id"],
                document_id=job["document_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
                error_code=error_category.value,
                error_message=error_message,
                failed_stage=stage,
                failed_by=self.worker_id,
            )
        else:
            result = self.job_repo.retry_ingestion_claim(
                job_id=job_id,
                owner_id=job["owner_id"],
                document_id=job["document_id"],
                claim_generation=job["claim_generation"],
                claim_id=job["claim_id"],
            )

        if result.status != DocumentWriteStatus.UPDATED:
            logger.warning(
                "Terminal operation rejected for job %s: %s",
                job_id,
                result.status,
            )
            return

        if should_fail:
            logger.error(
                "event=job_failed %s category=%s stage=%s",
                context,
                error_category.value,
                stage,
            )
            if job.get("batch_id") is not None:
                try:
                    self._finalize_batch_if_ready(
                        batch_id=job["batch_id"],
                        owner_id=job["owner_id"],
                    )
                except Exception:
                    logger.exception(
                        "Batch finalization attempt failed for batch %s",
                        job["batch_id"],
                    )
        else:
            logger.warning(
                "event=job_retry_scheduled %s category=%s stage=%s",
                context,
                error_category.value,
                stage,
            )

    def _finalize_batch_if_ready(
        self,
        *,
        batch_id: str,
        owner_id: str,
    ) -> None:


        finalizer = IngestionBatchFinalizer()
        finalizer.maybe_finalize_batch(
            batch_id=batch_id,
            owner_id=owner_id,
        )

def main() -> None:
    import sys
    from core.logging import setup_logging

    setup_logging(service="worker")
    worker_id = sys.argv[1] if len(sys.argv) > 1 else "worker-default"
    worker = IngestionWorker(worker_id)
    worker.run_forever()


if __name__ == "__main__":
    main()
