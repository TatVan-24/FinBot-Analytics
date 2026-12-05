import pytest

import core.database as database
from core.database import init_db
from repositories.artifact_repository import ArtifactRepository
from repositories.artifact_version_repository import ArtifactVersionRepository

@pytest.fixture
def repositories(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    init_db()

    return {
        "artifacts": ArtifactRepository(),
        "versions": ArtifactVersionRepository(),
    }


def make_artifact(
    artifact_id="artifact-1",
    owner_id="user-1",
    title="Gold Market Analysis",
):
    return {
        "id": artifact_id,
        "owner_id": owner_id,
        "title": title,
        "category": "Market Research",
        "type": "REPORT",
        "status": "draft",
        "created_at": "2026-12-04T08:00:00+00:00",
        "updated_at": "2026-12-04T08:00:00+00:00",
    }


def create_artifact(repository, **kwargs):
    return repository.create(make_artifact(**kwargs))


def test_create_artifact(repositories):
    repository = repositories["artifacts"]

    result = create_artifact(repository)

    assert result["id"] == "artifact-1"
    assert result["owner_id"] == "user-1"
    assert result["type"] == "REPORT"
    assert result["status"] == "draft"


def test_get_artifact_by_owner(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.get_by_id("artifact-1", "user-1")

    assert result is not None
    assert result["title"] == "Gold Market Analysis"


def test_get_artifact_rejects_other_owner(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.get_by_id("artifact-1", "user-2")

    assert result is None


def test_list_artifacts_with_filters(repositories):
    repository = repositories["artifacts"]

    create_artifact(repository)
    create_artifact(
        repository,
        artifact_id="artifact-2",
        owner_id="user-1",
        title="Apple Research",
    )
    create_artifact(
        repository,
        artifact_id="artifact-3",
        owner_id="user-2",
    )

    result = repository.list(
        owner_id="user-1",
        search="Gold",
        category="Market Research",
        status="draft",
        artifact_type="REPORT",
    )

    assert len(result) == 1
    assert result[0]["id"] == "artifact-1"


def test_update_artifact(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.update(
        "artifact-1",
        "user-1",
        {
            "title": "Updated Gold Analysis",
            "updated_at": "2026-12-04T09:00:00+00:00",
        },
    )

    assert result["title"] == "Updated Gold Analysis"
    assert result["updated_at"] == "2026-12-04T09:00:00+00:00"


def test_update_artifact_rejects_other_owner(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.update(
        "artifact-1",
        "user-2",
        {"title": "Unauthorized update"},
    )

    assert result is None


def test_delete_artifact(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.delete("artifact-1", "user-1")

    assert result is True
    assert repository.get_by_id("artifact-1", "user-1") is None


def test_delete_artifact_rejects_other_owner(repositories):
    repository = repositories["artifacts"]
    create_artifact(repository)

    result = repository.delete("artifact-1", "user-2")

    assert result is False
    assert repository.get_by_id("artifact-1", "user-1") is not None


def test_create_next_version_increments_version_number(repositories):
    artifacts = repositories["artifacts"]
    versions = repositories["versions"]

    create_artifact(artifacts)

    first = versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Initial report",
        html="<html>Version 1</html>",
        created_at="2026-12-04T08:00:00+00:00",
        version_id="version-1",
    )

    second = versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Updated report",
        html="<html>Version 2</html>",
        created_at="2026-12-04T09:00:00+00:00",
        version_id="version-2",
    )

    third = versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Final report",
        html="<html>Version 3</html>",
        created_at="2026-12-04T10:00:00+00:00",
        version_id="version-3",
    )

    assert first["version_number"] == 1
    assert second["version_number"] == 2
    assert third["version_number"] == 3


def test_old_versions_remain_unchanged(repositories):
    artifacts = repositories["artifacts"]
    versions = repositories["versions"]

    create_artifact(artifacts)

    versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Initial",
        html="<html>Original</html>",
        created_at="2026-12-04T08:00:00+00:00",
        version_id="version-1",
    )

    versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Updated",
        html="<html>Updated</html>",
        created_at="2026-12-04T09:00:00+00:00",
        version_id="version-2",
    )

    old_version = versions.get_by_number("artifact-1", 1)
    latest_version = versions.get_latest("artifact-1")

    assert old_version["html"] == "<html>Original</html>"
    assert latest_version["html"] == "<html>Updated</html>"
    assert latest_version["version_number"] == 2


def test_list_versions_returns_newest_first(repositories):
    artifacts = repositories["artifacts"]
    versions = repositories["versions"]

    create_artifact(artifacts)

    for number in range(1, 4):
        versions.create_next(
            artifact_id="artifact-1",
            task_id=None,
            summary=f"Version {number}",
            html=f"<html>Version {number}</html>",
            created_at=f"2026-12-04T0{number}:00:00+00:00",
            version_id=f"version-{number}",
        )

    result = versions.list_by_artifact("artifact-1")

    assert [item["version_number"] for item in result] == [3, 2, 1]


def test_delete_artifact_cascades_versions(repositories):
    artifacts = repositories["artifacts"]
    versions = repositories["versions"]

    create_artifact(artifacts)

    versions.create_next(
        artifact_id="artifact-1",
        task_id=None,
        summary="Initial",
        html="<html>Version 1</html>",
        created_at="2026-12-04T08:00:00+00:00",
        version_id="version-1",
    )

    artifacts.delete("artifact-1", "user-1")

    assert versions.get_by_id("version-1") is None
