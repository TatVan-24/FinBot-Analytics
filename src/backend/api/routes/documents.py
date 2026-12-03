from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from api.dependencies.auth import get_current_user_id
from schemas.documents.document import (
    DocumentListResponse,
    DocumentResponse,
)
from services.documents.service import DocumentService

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_document_service() -> DocumentService:
    return DocumentService()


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
    content = await file.read(10 * 1024 * 1024 + 1)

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


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_document(document_id, owner_id)


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: DocumentService = Depends(get_document_service),
):
    return service.delete_document(document_id, owner_id)