from fastapi import APIRouter, Depends, Query

from api.dependencies.auth import get_current_user_id
from schemas.reports.report import (
    ReportCreateRequest,
    ReportListResponse,
    ReportResponse,
)
from services.reports.service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


def get_report_service() -> ReportService:
    return ReportService()


@router.post("", response_model=ReportResponse, status_code=201)
def create_report(
    payload: ReportCreateRequest,
    owner_id: str = Depends(get_current_user_id),
    service: ReportService = Depends(get_report_service),
):
    return service.create_report(
        owner_id=owner_id,
        title=payload.title,
        category=payload.category,
        status=payload.status,
        summary=payload.summary,
        html=payload.html,
    )


@router.get("", response_model=ReportListResponse)
def list_reports(
    search: str | None = None,
    category: str | None = None,
    report_status: str | None = Query(default=None, alias="status"),
    owner_id: str = Depends(get_current_user_id),
    service: ReportService = Depends(get_report_service),
):
    items = service.list_reports(
        owner_id=owner_id,
        search=search,
        category=category,
        status=report_status,
    )

    return {"items": items, "total": len(items)}


@router.get("/{report_id}", response_model=ReportResponse)
def get_report(
    report_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ReportService = Depends(get_report_service),
):
    return service.get_report(report_id, owner_id)


@router.delete("/{report_id}")
def delete_report(
    report_id: str,
    owner_id: str = Depends(get_current_user_id),
    service: ReportService = Depends(get_report_service),
):
    return service.delete_report(report_id, owner_id)