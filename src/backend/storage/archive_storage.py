import hashlib
import json
from pathlib import Path


class ArchiveIntegrityError(RuntimeError):
    """Raised when an archived source cannot be verified."""


class LocalArchiveStorage:
    """Document archive with a deterministic object key and SHA-256 manifest."""

    def __init__(self, root_dir: Path | str | None = None):
        if root_dir is None:
            from core.config import get_settings
            root_dir = get_settings().archive_directory
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = Path(key)
        if candidate.name != key or key in {"", ".", ".."}:
            raise ValueError("Invalid archive key")
        path = (self.root_dir / key).resolve()
        if path.parent != self.root_dir.resolve():
            raise ValueError("Archive key escapes the archive directory")
        return path

    def archive(self, document_id: str, filename: str, content: bytes) -> dict:
        if not document_id or Path(document_id).name != document_id:
            raise ValueError("Invalid document_id")
        extension = Path(filename).suffix.lower()
        key = f"{document_id}{extension}"
        manifest_key = f"{document_id}.sha256.json"
        digest = hashlib.sha256(content).hexdigest()

        destination = self._path(key)
        manifest_path = self._path(manifest_key)
        temporary = self.root_dir / f".{document_id}.archive.tmp"
        manifest_temporary = self.root_dir / f".{document_id}.manifest.tmp"

        try:
            if destination.exists():
                existing_digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                if existing_digest != digest:
                    raise ArchiveIntegrityError(
                        "Existing archive content differs from the source"
                    )
            else:
                temporary.write_bytes(content)
                temporary.replace(destination)

            manifest = {
                "document_id": document_id,
                "filename": Path(filename).name,
                "archive_key": key,
                "sha256": digest,
            }
            if manifest_path.exists():
                existing = json.loads(manifest_path.read_text(encoding="utf-8"))
                if existing != manifest:
                    raise ArchiveIntegrityError(
                        "Existing archive manifest does not match the source"
                    )
            else:
                manifest_temporary.write_text(
                    json.dumps(manifest, sort_keys=True), encoding="utf-8"
                )
                manifest_temporary.replace(manifest_path)
        finally:
            temporary.unlink(missing_ok=True)
            manifest_temporary.unlink(missing_ok=True)

        return manifest

    def verify(self, document_id: str) -> dict:
        manifest_path = self._path(f"{document_id}.sha256.json")
        if not manifest_path.is_file():
            raise ArchiveIntegrityError("Archive manifest is missing")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("document_id") != document_id:
            raise ArchiveIntegrityError("Archive manifest document mismatch")

        archive_path = self._path(manifest["archive_key"])
        if not archive_path.is_file():
            raise ArchiveIntegrityError("Archived source is missing")

        actual_digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        if actual_digest != manifest.get("sha256"):
            raise ArchiveIntegrityError("Archive SHA-256 verification failed")
        return manifest
