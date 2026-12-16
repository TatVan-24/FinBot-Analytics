from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from api.dependencies.auth import get_current_user_id
from schemas.documents.document import (
    DocumentListResponse,
    DocumentResponse,
)
from schemas.documents.deletion import DeletionConfirmationRequest
from services.documents.service import DocumentService
from services.deletion.service import DeletionService
from core.config import get_settings

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_document_service() -> DocumentService:
    return DocumentService()


def get_deletion_service() -> DeletionService:
    return DeletionService()


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    owner_id: str = Depends(get_current_user_id),
    service: DocumentService = Depends(get_document_service),
):
    content = await file.read(
        get_settings().max_upload_size_bytes + 1
    )

    return service.upload_document(
        owner_id=owner_id,
        filename=file.filename or "",
        content=content,
        content_type=file.content_type,
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    search: str | None = None,
    file_extension: str | None = Query(default=None),
    document_status: str | None = Query(default=None, alias="status"),
    owner_id: str = Depends(get_current_user_id),
    service: DocumentService = Depends(get_document_service),
):
    items = service.list_documents(
        owner_id=owner_id,
        search=search,
        file_extension=file_extension,
        status=document_status,
    )

    return {"items": items, "total": len(items)}


@router.get("/deletion-operations")
def list_deletion_operations(
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    items = service.list_operations(owner_id)
    return {"items": items, "total": len(items)}


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_document(document_id, owner_id)


@router.post("/{document_id}/deletion-confirmation")
def request_document_deletion_confirmation(
    document_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    return service.request_confirmation(document_id, owner_id)


@router.delete("/{document_id}/deletion-confirmation")
def cancel_document_deletion_confirmation(
    document_id: str,
    payload: DeletionConfirmationRequest,
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    return service.cancel_confirmation(
        document_id, owner_id, payload.lock_token
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    payload: DeletionConfirmationRequest,
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    return service.confirm_and_execute(
        document_id, owner_id, payload.lock_token
    )


@router.get("/deletion-operations/{operation_id}")
def get_deletion_operation(
    operation_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    return service.get_operation(operation_id, owner_id)


@router.post("/deletion-operations/{operation_id}/retry")
def retry_deletion_operation(
    operation_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DeletionService = Depends(get_deletion_service),
):
    return service.retry(operation_id, owner_id)