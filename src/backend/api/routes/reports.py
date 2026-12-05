
from fastapi import APIRouter, Depends, Query

from api.dependencies.auth import get_current_user_id
from schemas.reports.report import (
    ReportCreateRequest,
    ReportListResponse,
    ReportResponse,
)
from services.artifacts.service import ArtifactService


router = APIRouter(prefix="/reports", tags=["Reports"])


def get_artifact_service() -> ArtifactService:
    return ArtifactService()


@router.post("", response_model=ReportResponse, status_code=201)
def create_report(
    payload: ReportCreateRequest,
    owner_id: str = Depends(get_current_user_id),
    service: ArtifactService = Depends(get_artifact_service),
):
    return service.create_artifact(
        owner_id=owner_id,
        title=payload.title,
        category=payload.category,
        status=payload.status,
        summary=payload.summary,
        html=payload.html,
        artifact_type=payload.type,
    )


@router.get("", response_model=ReportListResponse)
def list_reports(
    search: str | None = None,
    category: str | None = None,
    report_status: str | None = Query(default=None, alias="status"),
    report_type: str | None = Query(default=None, alias="type"),
    owner_id: str = Depends(get_current_user_id),
    service: ArtifactService = Depends(get_artifact_service),
):
    items = service.list_artifacts(
        owner_id=owner_id,
        search=search,
        category=category,
        status=report_status,
        artifact_type=report_type,
    )

    return {"items": items, "total": len(items)}

@router.get("/categories")
def list_report_categories(
    owner_id: str = Depends(get_current_user_id),
    service: ArtifactService = Depends(get_artifact_service),
):
    return {
        "items": service.list_categories(owner_id)
    }

@router.get("/{report_id}", response_model=ReportResponse)
def get_report(
    report_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ArtifactService = Depends(get_artifact_service),
):
    return service.get_artifact(report_id, owner_id)


@router.delete("/{report_id}")
def delete_report(
    report_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ArtifactService = Depends(get_artifact_service),
):
    return service.delete_artifact(report_id, owner_id)
