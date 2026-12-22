
import pytest

import core.database as database
from core.database import init_db
from core.exceptions import InvariantViolationError
from repositories.rag_namespace_repository import RagNamespaceRepository


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "test.db")
    init_db()

    repository = RagNamespaceRepository()
    repository.ensure_default_namespace()
    return repository


def test_ensure_default_namespace_is_idempotent(repo):
    first = repo.ensure_default_namespace()
    second = repo.ensure_default_namespace()

    assert first["id"] == second["id"]
    assert first["name"] == "default"


def test_create_generation_starts_building(repo):
    generation = repo.create_generation(
        "gen-001",
        compatibility={"embedding_model": "test"},
    )

    assert generation["id"] == "gen-001"
    assert generation["status"] == "building"


def test_create_generation_is_idempotent(repo):
    first = repo.create_generation("gen-001")
    second = repo.create_generation("gen-001")

    assert first["id"] == second["id"]
    assert first["created_at"] == second["created_at"]


def test_generation_lifecycle_building_to_ready(repo):
    repo.create_generation("gen-001")

    validating = repo.mark_generation_validating("gen-001")
    assert validating["status"] == "validating"

    ready = repo.mark_generation_ready("gen-001")
    assert ready["status"] == "ready"


def test_ready_generation_can_be_activated(repo):
    repo.create_generation("gen-001")
    repo.mark_generation_ready("gen-001")

    active = repo.activate_generation("gen-001")

    assert active["status"] == "active"
    assert repo.get_active_generation()["id"] == "gen-001"


def test_activation_retires_previous_generation_atomically(repo):
    repo.create_generation("gen-001")
    repo.mark_generation_ready("gen-001")
    repo.activate_generation("gen-001")

    repo.create_generation("gen-002")
    repo.mark_generation_ready("gen-002")
    repo.activate_generation("gen-002")

    assert repo.get_generation("gen-001")["status"] == "retired"
    assert repo.get_generation("gen-002")["status"] == "active"
    assert repo.get_active_generation()["id"] == "gen-002"


def test_building_generation_cannot_be_activated(repo):
    repo.create_generation("gen-001")

    with pytest.raises(ValueError, match="Only ready"):
        repo.activate_generation("gen-001")

    assert repo.get_active_generation() is None
    assert repo.get_generation("gen-001")["status"] == "building"


def test_failed_generation_cannot_be_activated(repo):
    repo.create_generation("gen-001")
    repo.fail_generation("gen-001")

    with pytest.raises(ValueError, match="Only ready"):
        repo.activate_generation("gen-001")

    assert repo.get_active_generation() is None


def test_active_generation_cannot_be_failed(repo):
    repo.create_generation("gen-001")
    repo.mark_generation_ready("gen-001")
    repo.activate_generation("gen-001")

    with pytest.raises(ValueError, match="Cannot fail"):
        repo.fail_generation("gen-001")

    assert repo.get_active_generation()["id"] == "gen-001"


def test_activation_rejects_generation_from_another_namespace(repo):
    with database.get_db() as db:
        db.execute(
            """
            INSERT INTO rag_namespaces (
                id, name, active_generation_id, created_at, updated_at
            )
            VALUES ('other', 'other', NULL, 'now', 'now')
            """
        )
        db.execute(
            """
            INSERT INTO rag_index_generations (
                id, namespace_id, status, compatibility_json,
                created_at, updated_at
            )
            VALUES ('gen-other', 'other', 'ready', NULL, 'now', 'now')
            """
        )

    with pytest.raises(ValueError, match="Generation not found"):
        repo.activate_generation("gen-other", namespace="default")


def test_get_building_generation_returns_none_when_no_building(repo):
    """Không có generation 'building' → trả về None."""
    building = repo.get_building_generation("default")
    assert building is None


def test_get_building_generation_returns_single_building(repo):
    """Có đúng 1 generation 'building' → trả về generation đó."""
    repo.create_generation("gen-001")

    building = repo.get_building_generation("default")

    assert building is not None
    assert building["id"] == "gen-001"
    assert building["status"] == "building"


def test_get_building_generation_raises_on_multiple_building(repo):
    """Có >= 2 generation 'building' → Raise InvariantViolationError (không âm thầm chọn)."""
    # Chèn trực tiếp 2 generation 'building' vào DB để mô phỏng lỗi invariant
    with database.get_db() as db:
        namespace_row = db.execute(
            "SELECT id FROM rag_namespaces WHERE name = 'default'"
        ).fetchone()

        db.execute(
            """
            INSERT INTO rag_index_generations
            (id, namespace_id, status, compatibility_json, created_at, updated_at)
            VALUES ('gen-bad-1', ?, 'building', '{}', 'now', 'now')
            """,
            (namespace_row["id"],)
        )
        db.execute(
            """
            INSERT INTO rag_index_generations
            (id, namespace_id, status, compatibility_json, created_at, updated_at)
            VALUES ('gen-bad-2', ?, 'building', '{}', 'now', 'now')
            """,
            (namespace_row["id"],)
        )

    with pytest.raises(InvariantViolationError) as exc_info:
        repo.get_building_generation("default")

    # Kiểm tra message có chứa biến động (không hardcode)
    assert "Multiple building generations found for namespace 'default'" in exc_info.value.message
    assert exc_info.value.details["found_count"] == 2
    assert "gen-bad-1" in exc_info.value.details["generation_ids"]
    assert "gen-bad-2" in exc_info.value.details["generation_ids"]


def test_get_building_generation_ignores_other_statuses(repo):
    """Generation ở các trạng thái khác (active, ready, validating, failed) KHÔNG được trả về."""
    # Tạo và chuyển sang validating
    repo.create_generation("gen-validating")
    repo.mark_generation_validating("gen-validating")
    assert repo.get_building_generation("default") is None

    # Tạo và chuyển sang ready
    repo.create_generation("gen-ready")
    repo.mark_generation_ready("gen-ready")
    assert repo.get_building_generation("default") is None

    # Tạo và chuyển sang active
    repo.create_generation("gen-active")
    repo.mark_generation_ready("gen-active")
    repo.activate_generation("gen-active")
    assert repo.get_building_generation("default") is None


def test_get_building_generation_respects_namespace_variable(repo):
    """Query phải sử dụng biến namespace truyền vào, không hardcode 'default'."""
    # Tạo namespace 'custom-ns'
    with database.get_db() as db:
        db.execute(
            """
            INSERT INTO rag_namespaces (id, name, active_generation_id, created_at, updated_at)
            VALUES ('custom-id', 'custom-ns', NULL, 'now', 'now')
            """
        )
        db.execute(
            """
            INSERT INTO rag_index_generations 
            (id, namespace_id, status, compatibility_json, created_at, updated_at)
            VALUES ('gen-custom', 'custom-id', 'building', '{}', 'now', 'now')
            """
        )

    # Query 'default' không thấy
    assert repo.get_building_generation("default") is None

    # Query 'custom-ns' (truyền biến) thấy chính xác generation đó
    custom_building = repo.get_building_generation("custom-ns")
    assert custom_building is not None
    assert custom_building["id"] == "gen-custom"