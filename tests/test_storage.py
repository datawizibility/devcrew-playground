import pytest
from app.services.storage import LocalStorageBackend, get_storage


def test_local_storage_upload_and_download(tmp_path):
    backend = LocalStorageBackend(base_dir=str(tmp_path))
    content = b"PDF invoice content sample"
    filename = "invoice_001.pdf"
    
    key = backend.upload(content=content, filename=filename, content_type="application/pdf", prefix="tenant_123")
    assert key.startswith("tenant_123/")
    assert key.endswith(".pdf")
    
    downloaded = backend.download(key)
    assert downloaded == content


def test_get_storage_returns_configured_backend(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.storage_local_dir", str(tmp_path))
    storage = get_storage()
    assert isinstance(storage, LocalStorageBackend)
