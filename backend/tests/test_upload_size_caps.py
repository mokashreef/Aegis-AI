"""Oversized uploads must be rejected with 413, not buffered unbounded."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api import routes
from aegis_core.config import settings
from aegis_core.memory.document_rag import document_rag_engine


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(routes, "MAX_AUDIO_UPLOAD_BYTES", 10)
    monkeypatch.setattr(routes, "MAX_DOCUMENT_UPLOAD_BYTES", 10)
    monkeypatch.setattr(
        document_rag_engine,
        "index_document",
        lambda target_path, filename: {"doc_id": "doc_test", "filename": filename},
    )
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    return TestClient(app), tmp_path


def test_oversized_audio_upload_is_413(client):
    http, _ = client
    resp = http.post("/api/voice/transcribe", files={"file": ("a.webm", b"x" * 11)})
    assert resp.status_code == 413


def test_oversized_document_upload_is_413_and_leaves_no_partial_file(client):
    http, tmp_path = client
    resp = http.post(
        "/api/documents/upload", files={"file": ("big.txt", b"x" * 11, "text/plain")}
    )
    assert resp.status_code == 413
    assert not (tmp_path / "cache" / "documents" / "big.txt").exists()


def test_document_upload_at_limit_still_works(client):
    http, _ = client
    resp = http.post(
        "/api/documents/upload", files={"file": ("ok.txt", b"x" * 10, "text/plain")}
    )
    assert resp.status_code == 200
    assert resp.json()["doc_id"] == "doc_test"
