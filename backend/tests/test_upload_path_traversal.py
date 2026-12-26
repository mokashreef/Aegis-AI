"""
Document upload filename sanitization tests.

The multipart filename is client-controlled; "../../evil.txt" (or the
Windows form "..\\..\\evil.txt") must never write outside the upload
directory, while ordinary names -- including Arabic ones -- keep working.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api.routes import router
from aegis_core.config import settings
from aegis_core.memory.document_rag import document_rag_engine


@pytest.fixture()
def upload_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    indexed = {}

    def fake_index(target_path, filename):
        indexed["target_path"] = target_path
        indexed["filename"] = filename
        return {"doc_id": "doc_test", "filename": filename, "chunk_count": 1}

    monkeypatch.setattr(document_rag_engine, "index_document", fake_index)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return TestClient(app), tmp_path, indexed


def _upload(client, filename, content=b"hello"):
    return client.post(
        "/api/documents/upload",
        files={"file": (filename, content, "text/plain")},
    )


@pytest.mark.parametrize(
    "filename,expected_name",
    [
        ("../../evil.txt", "evil.txt"),
        ("..\\..\\evil_win.txt", "evil_win.txt"),
        ("/absolute/path/evil_abs.txt", "evil_abs.txt"),
        ("sub/dir/report.txt", "report.txt"),
    ],
)
def test_traversal_filename_is_flattened_into_upload_dir(
    upload_client, filename, expected_name
):
    client, storage_dir, indexed = upload_client
    upload_dir = storage_dir / "cache" / "documents"

    res = _upload(client, filename)

    assert res.status_code == 200
    assert res.json()["filename"] == expected_name
    assert (upload_dir / expected_name).read_bytes() == b"hello"
    assert indexed["target_path"].parent == upload_dir.resolve()
    # Nothing escaped: ../../ from cache/documents would land in storage_dir.
    assert not (storage_dir / expected_name).exists()
    assert not list(upload_dir.glob("*\\*"))


@pytest.mark.parametrize("filename", ["..", ".", "../", "..\\"])
def test_dot_only_filename_is_rejected(upload_client, filename):
    client, storage_dir, _indexed = upload_client

    res = _upload(client, filename)

    assert res.status_code == 400
    upload_dir = storage_dir / "cache" / "documents"
    assert list(upload_dir.iterdir()) == []


def test_arabic_filename_still_works(upload_client):
    client, storage_dir, _indexed = upload_client
    upload_dir = storage_dir / "cache" / "documents"

    res = _upload(client, "مستند_مهم.txt", content="مرحباً".encode("utf-8"))

    assert res.status_code == 200
    assert res.json()["filename"] == "مستند_مهم.txt"
    assert (upload_dir / "مستند_مهم.txt").read_bytes() == "مرحباً".encode("utf-8")
