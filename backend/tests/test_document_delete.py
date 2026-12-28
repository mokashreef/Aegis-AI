"""Deleting an unknown document must 404, not report a fake success."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api import routes
from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.document_rag import DocumentRAGEngine


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = DocumentRAGEngine(db=DatabaseEngine(db_path=tmp_path / "rag.db"))
    monkeypatch.setattr(routes, "document_rag_engine", engine, raising=False)
    # The endpoint imports the engine lazily; patch the source module too.
    import aegis_core.memory.document_rag as rag_module

    monkeypatch.setattr(rag_module, "document_rag_engine", engine)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    return TestClient(app), engine


def test_delete_unknown_document_is_404(client):
    http, _ = client
    resp = http.delete("/api/documents/doc_missing")
    assert resp.status_code == 404


def test_delete_existing_document_then_404_on_repeat(client, tmp_path):
    http, engine = client
    doc = tmp_path / "note.txt"
    doc.write_text("Aegis deletes documents honestly.", encoding="utf-8")
    indexed = engine.index_document(doc, "note.txt")
    doc_id = indexed["doc_id"]
    resp = http.delete(f"/api/documents/{doc_id}")
    assert resp.status_code == 200
    assert resp.json() == {"doc_id": doc_id, "deleted": True}
    assert http.delete(f"/api/documents/{doc_id}").status_code == 404
