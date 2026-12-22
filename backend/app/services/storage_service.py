import shutil
from pathlib import Path
from typing import Protocol

from app.config import settings


class StorageError(RuntimeError):
    """Raised on unsafe storage keys or storage I/O failures."""


class StorageBackend(Protocol):
    """Storage abstraction so cloud object storage can replace local disk later."""

    def save_bytes(self, storage_key: str, content: bytes) -> None: ...

    def read_bytes(self, storage_key: str) -> bytes: ...

    def resolve_path(self, storage_key: str) -> Path: ...

    def exists(self, storage_key: str) -> bool: ...

    def delete(self, storage_key: str) -> None: ...

    def delete_subject_dir(self, subject_id: str) -> None: ...


class LocalStorageService:
    """Stores uploaded documents on local disk outside the frontend directory."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, relative_key: str) -> Path:
        if not relative_key or "\x00" in relative_key:
            raise StorageError("Invalid storage key.")
        normalized = relative_key.replace("\\", "/").lstrip("/")
        target = (self.base_dir / normalized).resolve()
        if target == self.base_dir or not target.is_relative_to(self.base_dir):
            raise StorageError("Storage key escapes configured upload directory.")
        return target

    def save_bytes(self, storage_key: str, content: bytes) -> None:
        target = self._safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.write_bytes(content)
        except OSError as exc:
            if target.exists():
                target.unlink(missing_ok=True)
            raise StorageError("Failed to write uploaded file to storage.") from exc

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._safe_path(storage_key)
        if not target.is_file():
            raise StorageError("Stored file could not be found.")
        try:
            return target.read_bytes()
        except OSError as exc:
            raise StorageError("Failed to read stored file.") from exc

    def resolve_path(self, storage_key: str) -> Path:
        return self._safe_path(storage_key)

    def exists(self, storage_key: str) -> bool:
        try:
            return self._safe_path(storage_key).is_file()
        except StorageError:
            return False

    def delete(self, storage_key: str) -> None:
        target = self._safe_path(storage_key)
        if target.exists():
            target.unlink(missing_ok=True)
        parent = target.parent
        while parent != self.base_dir:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    def delete_subject_dir(self, subject_id: str) -> None:
        if not subject_id or "/" in subject_id or "\\" in subject_id:
            raise StorageError("Invalid subject directory key.")
        subject_dir = self._safe_path(subject_id)
        if subject_dir.exists() and subject_dir.is_dir():
            shutil.rmtree(subject_dir, ignore_errors=True)


_default_storage = LocalStorageService(settings.upload_dir)


def get_storage() -> StorageBackend:
    """FastAPI dependency returning the configured storage backend."""
    return _default_storage
