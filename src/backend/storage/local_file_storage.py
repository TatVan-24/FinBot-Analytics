
from pathlib import Path
from uuid import uuid4


BACKEND_DIR = Path(__file__).resolve().parents[1]


class LocalFileStorage:
    """Store uploaded files on the local filesystem."""

    def __init__(self, root_dir: Path | None = None):
        if root_dir is None:
            from core.config import get_settings
            root_dir = get_settings().upload_directory

        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def save(self, content: bytes, extension: str) -> str:
        """Save file content and return its storage key."""
        extension = extension.lower().lstrip(".")

        if not extension.isalnum():
            raise ValueError("Invalid file extension")

        storage_key = f"{uuid4().hex}.{extension}"
        destination = self.root_dir / storage_key
        temporary = self.root_dir / f".{uuid4().hex}.tmp"

        try:
            temporary.write_bytes(content)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

        return storage_key

    def get_path(self, storage_key: str) -> Path:
        """Resolve a storage key safely inside the storage directory."""
        if not storage_key or Path(storage_key).name != storage_key:
            raise ValueError("Invalid storage key")

        path = (self.root_dir / storage_key).resolve()

        if not path.is_relative_to(self.root_dir.resolve()):
            raise ValueError("Invalid storage path")

        return path

    def read(self, storage_key: str) -> bytes:
        path = self.get_path(storage_key)

        if not path.is_file():
            raise FileNotFoundError("Stored file not found")

        return path.read_bytes()

    def delete(self, storage_key: str) -> bool:
        path = self.get_path(storage_key)

        if not path.is_file():
            return False

        path.unlink()
        return True
