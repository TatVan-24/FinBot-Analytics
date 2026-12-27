from pathlib import Path


def test_db_env_selects_independent_backend_rag_and_storage_paths(monkeypatch):
    from shared.database_paths import get_runtime_paths

    local = get_runtime_paths("local")
    prod = get_runtime_paths("prod")
    test = get_runtime_paths("test")

    assert local.backend_database.name == "app.db"
    assert local.rag_database.name == "index.db"
    assert prod.backend_database.name == "prod_app.db"
    assert prod.rag_database.name == "prod_index.db"
    assert test.backend_database.name == "test_app.db"
    assert test.rag_database.name == "test_index.db"

    assert local.backend_database != prod.backend_database
    assert local.rag_database != prod.rag_database
    assert local.upload_directory != prod.upload_directory
    assert local.archive_directory != prod.archive_directory
    assert test.upload_directory != local.upload_directory
    assert test.archive_directory != prod.archive_directory


def test_db_env_is_read_from_environment(monkeypatch):
    from shared.database_paths import get_runtime_paths

    monkeypatch.setenv("DB_ENV", "prod")
    assert get_runtime_paths().environment == "prod"
    assert get_runtime_paths().backend_database.name == "prod_app.db"


def test_invalid_db_env_fails_closed(monkeypatch):
    import pytest
    from shared.database_paths import get_runtime_paths

    monkeypatch.setenv("DB_ENV", "production")
    with pytest.raises(ValueError):
        get_runtime_paths()


def test_product_db_tag_defaults_runtime_out_of_local_auth_mode(monkeypatch):
    from core.config import Settings

    monkeypatch.setenv("DB_ENV", "prod")
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    settings = Settings(_env_file=None)
    assert settings.db_env == "prod"
    assert settings.environment == "prod"


def test_settings_paths_follow_db_env_from_backend_working_directory(
    monkeypatch, tmp_path
):
    from core.config import Settings

    monkeypatch.setenv("DB_ENV", "prod")
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.chdir(tmp_path)

    settings = Settings(_env_file=None)
    from shared.database_paths import get_runtime_paths

    expected = get_runtime_paths("prod")
    assert settings.db_env == "prod"
    assert settings.environment == "prod"
    assert settings.upload_directory == expected.upload_directory
    assert settings.archive_directory == expected.archive_directory


def test_settings_loads_env_file_from_project_root_not_working_directory():
    from core.config import Settings
    from shared.database_paths import PROJECT_ROOT

    assert Settings.model_config["env_file"] == PROJECT_ROOT / ".env"
