from datetime import datetime, timezone
from uuid import uuid4

from core.exceptions import AppException
from repositories.report_repository import ReportRepository


REPORT_STATUSES = {"draft", "completed"}

REPORT_CATEGORIES = {
    "Market Research",
    "Company Research",
    "Anomaly Detection",
}


class ReportService:
    def __init__(
        self,
        repository: ReportRepository | None = None,
    ):
        self.repository = repository or ReportRepository()

    def create_report(
        self,
        owner_id: str,
        title: str,
        category: str,
        summary: str = "",
        html: str = "",
        status: str = "draft",
    ):
        title = title.strip() if title else ""

        if not title:
            raise AppException(
                status_code=422,
                code="INVALID_REPORT_TITLE",
                message="Report title is required.",
            )

        if category not in REPORT_CATEGORIES:
            raise AppException(
                status_code=422,
                code="INVALID_REPORT_CATEGORY",
                message="Invalid report category.",
            )

        status = status.lower()

        if status not in REPORT_STATUSES:
            raise AppException(
                status_code=422,
                code="INVALID_REPORT_STATUS",
                message="Invalid report status.",
            )

        now = datetime.now(timezone.utc).isoformat()

        report = {
            "id": str(uuid4()),
            "owner_id": owner_id,
            "title": title,
            "category": category,
            "status": status,
            "summary": summary,
            "html": html,
            "created_at": now,
            "updated_at": now,
        }

        return self.repository.create(report)

    def list_reports(
        self,
        owner_id: str,
        search: str | None = None,
        category: str | None = None,
        status: str | None = None,
    ):
        if category and category not in REPORT_CATEGORIES:
            raise AppException(
                status_code=422,
                code="INVALID_REPORT_CATEGORY",
                message="Invalid report category.",
            )

        if status:
            status = status.lower()

            if status not in REPORT_STATUSES:
                raise AppException(
                    status_code=422,
                    code="INVALID_REPORT_STATUS",
                    message="Invalid report status.",
                )

        return self.repository.list(
            owner_id=owner_id,
            search=search,
            category=category,
            status=status,
        )

    def get_report(self, report_id: str, owner_id: str):
        report = self.repository.get_by_id(report_id, owner_id)

        if report is None:
            raise AppException(
                status_code=404,
                code="REPORT_NOT_FOUND",
                message="Report not found.",
            )

        return report

    def delete_report(self, report_id: str, owner_id: str):
        report = self.get_report(report_id, owner_id)

        deleted = self.repository.delete(report_id, owner_id)

        if not deleted:
            raise AppException(
                status_code=404,
                code="REPORT_NOT_FOUND",
                message="Report not found.",
            )

        return {"id": report["id"], "deleted": True}