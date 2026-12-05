
from unittest.mock import Mock

import pytest

from core.exceptions import AppException
from api.routes.reports import get_artifact_service
from services.artifacts.service import ArtifactService

@pytest.fixture
def artifact_repository():
    return Mock()


@pytest.fixture
def version_repository():
    return Mock()


@pytest.fixture
def service(artifact_repository, version_repository):
    return ArtifactService(
        artifact_repository=artifact_repository,
        version_repository=version_repository,
    )


def test_create_artifact_creates_first_version(
    service,
    artifact_repository,
    version_repository,
):
    artifact_repository.create.side_effect = lambda item: item
    version_repository.create_next.return_value = {
        "id": "version-1",
        "version_number": 1,
        "summary": "Summary",
        "html": "<html>Report</html>",
    }

    result = service.create_artifact(
        owner_id="user-1",
        title="Gold Research",
        category="Custom Category",
        summary="Summary",
        html="<html>Report</html>",
        artifact_type="REPORT",
    )

    assert result["title"] == "Gold Research"
    assert result["category"] == "Custom Category"
    assert result["type"] == "REPORT"
    assert result["summary"] == "Summary"
    assert result["html"] == "<html>Report</html>"

    version_repository.create_next.assert_called_once()


def test_create_artifact_rejects_empty_title(service, artifact_repository):
    with pytest.raises(AppException):
        service.create_artifact(
            owner_id="user-1",
            title=" ",
            category="Research",
        )

    artifact_repository.create.assert_not_called()


def test_create_artifact_rejects_empty_category(
    service,
    artifact_repository,
):
    with pytest.raises(AppException):
        service.create_artifact(
            owner_id="user-1",
            title="Research",
            category=" ",
        )

    artifact_repository.create.assert_not_called()


def test_create_artifact_accepts_dynamic_category(
    service,
    artifact_repository,
    version_repository,
):
    artifact_repository.create.side_effect = lambda item: item
    version_repository.create_next.return_value = {
        "summary": "",
        "html": "",
    }

    result = service.create_artifact(
        owner_id="user-1",
        title="Research",
        category="A New Category",
    )

    assert result["category"] == "A New Category"


def test_create_artifact_rejects_invalid_status(
    service,
    artifact_repository,
):
    with pytest.raises(AppException):
        service.create_artifact(
            owner_id="user-1",
            title="Research",
            category="Research",
            status="unknown",
        )

    artifact_repository.create.assert_not_called()


def test_list_artifacts_returns_latest_version(
    service,
    artifact_repository,
    version_repository,
):
    artifact_repository.list.return_value = [
        {
            "id": "artifact-1",
            "owner_id": "user-1",
            "title": "Gold Research",
            "category": "Research",
            "type": "REPORT",
            "status": "completed",
            "created_at": "2026-12-04T08:00:00+00:00",
            "updated_at": "2026-12-04T09:00:00+00:00",
        }
    ]

    version_repository.get_latest.return_value = {
        "summary": "Latest summary",
        "html": "<html>Latest</html>",
    }

    result = service.list_artifacts("user-1")

    assert result[0]["summary"] == "Latest summary"
    assert result[0]["html"] == "<html>Latest</html>"


def test_get_artifact_not_found(service, artifact_repository):
    artifact_repository.get_by_id.return_value = None

    with pytest.raises(AppException) as exc:
        service.get_artifact("artifact-1", "user-1")

    assert exc.value.status_code == 404


def test_delete_artifact(service, artifact_repository, version_repository):
    artifact_repository.get_by_id.return_value = {
        "id": "artifact-1",
        "owner_id": "user-1",
    }
    version_repository.get_latest.return_value = None
    artifact_repository.delete.return_value = True

    result = service.delete_artifact("artifact-1", "user-1")

    assert result == {"id": "artifact-1", "deleted": True}
    artifact_repository.delete.assert_called_once_with(
        "artifact-1",
        "user-1",
    )
