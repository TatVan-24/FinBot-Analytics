from fastapi import APIRouter, Depends

from api.dependencies.auth import get_current_user_id
from core.exceptions import AppException
from schemas.ingestion_batches.batch import (
    BatchCreateRequest,
    BatchDetailResponse,
    BatchResponse,
)
from services.ingestion_batch_service import IngestionBatchService
from repositories.ingestion_batch_repository import (
    IngestionBatchRepository,
)


router = APIRouter(
    prefix="/ingestion-batches",
    tags=["Ingestion Batches"],
)


def get_batch_service() -> IngestionBatchService:
    return IngestionBatchService()


def get_batch_repository() -> IngestionBatchRepository:
    return IngestionBatchRepository()


@router.post("", response_model=BatchResponse, status_code=201)
def create_batch(
    payload: BatchCreateRequest,
    owner_id: str = Depends(get_current_user_id),
    service: IngestionBatchService = Depends(get_batch_service),
):
    return service.create_batch(
        owner_id=owner_id,
        document_ids=payload.document_ids,
    )


@router.get("/{batch_id}", response_model=BatchDetailResponse)
def get_batch(
    batch_id: str,
    owner_id: str = Depends(get_current_user_id),
    repo: IngestionBatchRepository = Depends(get_batch_repository),
):
    batch = repo.get_batch(batch_id, owner_id)
    if batch is None:
        raise AppException(
            404,
            "BATCH_NOT_FOUND",
            "Batch not found.",
        )

    members = repo.list_member_jobs(batch_id, owner_id)

    return {
        **batch,
        "members": [
            {
                "document_id": m.document_id,
                "job_id": m.job_id,
                "job_status": m.job_status,
                "membership_status": m.membership_status,
                "indexed_at": m.indexed_at,
                "job_error_message": m.job_error_message,
            }
            for m in members
        ],
    }

@router.post("/{batch_id}/retry", response_model=BatchResponse)
def retry_batch(
    batch_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: IngestionBatchService = Depends(get_batch_service),
):
    return service.retry_batch(batch_id=batch_id, owner_id=owner_id)