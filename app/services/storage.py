import os
import uuid
from pathlib import Path
from typing import Protocol

from app.config import settings


class StorageBackend(Protocol):
    def upload(self, content: bytes, filename: str, content_type: str, prefix: str = "") -> str:
        """Upload binary content and return the storage_key."""
        ...

    def download(self, storage_key: str) -> bytes:
        """Download binary content given storage_key."""
        ...

    def delete(self, storage_key: str) -> None:
        """Delete file associated with storage_key."""
        ...


class LocalStorageBackend:
    def __init__(self, base_dir: str | None = None) -> None:
        self.base_dir = Path(base_dir or settings.storage_local_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def upload(self, content: bytes, filename: str, content_type: str, prefix: str = "") -> str:
        ext = Path(filename).suffix
        unique_name = f"{uuid.uuid4().hex}{ext}"
        rel_path = Path(prefix) / unique_name if prefix else Path(unique_name)
        full_path = self.base_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)
        return rel_path.as_posix()

    def download(self, storage_key: str) -> bytes:
        full_path = self.base_dir / Path(storage_key)
        if not full_path.exists():
            raise FileNotFoundError(f"File not found: {storage_key}")
        return full_path.read_bytes()

    def delete(self, storage_key: str) -> None:
        full_path = self.base_dir / Path(storage_key)
        if full_path.exists():
            full_path.unlink()


def get_storage() -> StorageBackend:
    if settings.storage_backend == "local":
        return LocalStorageBackend()
    raise NotImplementedError(f"Storage backend '{settings.storage_backend}' not yet supported")
