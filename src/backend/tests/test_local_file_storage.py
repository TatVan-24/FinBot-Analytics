
import pytest

from storage.local_file_storage import LocalFileStorage


@pytest.fixture
def storage(tmp_path):
    return LocalFileStorage(root_dir=tmp_path / "uploads")


def test_save_file(storage):
    content = b"Financial Analysis Test"

    storage_key = storage.save(content, "txt")

    assert storage_key.endswith(".txt")
    assert storage.get_path(storage_key).is_file()


def test_read_file(storage):
    content = b"Financial report content"

    storage_key = storage.save(content, "pdf")

    assert storage.read(storage_key) == content


def test_delete_file(storage):
    storage_key = storage.save(b"test content", "txt")

    result = storage.delete(storage_key)

    assert result is True
    assert not storage.get_path(storage_key).exists()


def test_delete_nonexistent_file(storage):
    result = storage.delete("nonexistent.txt")

    assert result is False


def test_reject_path_traversal(storage):
    with pytest.raises(ValueError):
        storage.get_path("../outside.txt")


def test_reject_invalid_extension(storage):
    with pytest.raises(ValueError):
        storage.save(b"test", "../txt")


def test_read_nonexistent_file(storage):
    with pytest.raises(FileNotFoundError):
        storage.read("missing.txt")
