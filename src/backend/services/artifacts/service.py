
from datetime import datetime, timezone
from uuid import uuid4

from core.exceptions import AppException
from repositories.artifact_repository import ArtifactRepository
from repositories.artifact_version_repository import ArtifactVersionRepository


ARTIFACT_STATUSES = {"draft", "completed"}
ARTIFACT_TYPES = {"NOTE", "REPORT"}


class ArtifactService:
    def __init__(
        self,
        artifact_repository=None,
        version_repository=None,
    ):
        self.artifact_repository = (
            artifact_repository or ArtifactRepository()
        )
        self.version_repository = (
            version_repository or ArtifactVersionRepository()
        )

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _to_response(artifact, version):
        return {
            **artifact,
            "summary": version["summary"] if version else "",
            "html": version["html"] if version else "",
        }

    def create_artifact(
        self,
        owner_id,
        title,
        category,
        summary="",
        html="",
        status="draft",
        artifact_type="REPORT",
    ):
        title = title.strip() if title else ""
        category = category.strip() if category else ""

        if not title:
            raise AppException(
                422,
                "INVALID_REPORT_TITLE",
                "Report title is required.",
            )

        if not category:
            raise AppException(
                422,
                "INVALID_REPORT_CATEGORY",
                "Artifact category is required.",
            )

        status = status.lower()

        if status not in ARTIFACT_STATUSES:
            raise AppException(
                422,
                "INVALID_REPORT_STATUS",
                "Invalid report status.",
            )

        artifact_type = artifact_type.upper()

        if artifact_type not in ARTIFACT_TYPES:
            raise AppException(
                422,
                "INVALID_REPORT_TYPE",
                "Invalid report type.",
            )

        now = self._now()
        artifact_id = str(uuid4())

        artifact = {
            "id": artifact_id,
            "owner_id": owner_id,
            "title": title,
            "category": category,
            "type": artifact_type,
            "status": status,
            "created_at": now,
            "updated_at": now,
        }

        created_artifact = self.artifact_repository.create(artifact)

        try:
            version = self.version_repository.create_next(
                artifact_id=artifact_id,
                task_id=None,
                summary=summary or "",
                html=html or "",
                created_at=now,
                version_id=str(uuid4()),
            )
        except Exception:
            # Compensate if the initial version cannot be created.
            self.artifact_repository.delete(artifact_id, owner_id)
            raise

        return self._to_response(created_artifact, version)

    def list_artifacts(
        self,
        owner_id,
        search=None,
        category=None,
        status=None,
        artifact_type=None,
    ):
        if status:
            status = status.lower()

            if status not in ARTIFACT_STATUSES:
                raise AppException(
                    422,
                    "INVALID_REPORT_STATUS",
                    "Invalid report status.",
                )

        if artifact_type:
            artifact_type = artifact_type.upper()

            if artifact_type not in ARTIFACT_TYPES:
                raise AppException(
                    422,
                    "INVALID_REPORT_TYPE",
                    "Invalid report type.",
                )

        artifacts = self.artifact_repository.list(
            owner_id=owner_id,
            search=search,
            category=category,
            status=status,
            artifact_type=artifact_type,
        )

        results = []

        for artifact in artifacts:
            version = self.version_repository.get_latest(
                artifact["id"]
            )
            results.append(self._to_response(artifact, version))

        return results

    def get_artifact(self, artifact_id, owner_id):
        artifact = self.artifact_repository.get_by_id(
            artifact_id,
            owner_id,
        )

        if artifact is None:
            raise AppException(
                404,
                "REPORT_NOT_FOUND",
                "Report not found.",
            )

        version = self.version_repository.get_latest(artifact_id)

        return self._to_response(artifact, version)

    def delete_artifact(self, artifact_id, owner_id):
        artifact = self.get_artifact(artifact_id, owner_id)

        deleted = self.artifact_repository.delete(
            artifact_id,
            owner_id,
        )

        if not deleted:
            raise AppException(
                404,
                "REPORT_NOT_FOUND",
                "Report not found.",
            )

        return {
            "id": artifact["id"],
            "deleted": True,
        }

    def list_categories(self, owner_id):
        return self.artifact_repository.list_categories(owner_id)