"""The latest-screen endpoint must serve the newest capture, typed right."""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api import routes
from aegis_core.config import settings


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    shots = tmp_path / "cache" / "screenshots"
    shots.mkdir(parents=True)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    return TestClient(app), shots


def _write(path, content, mtime):
    path.write_bytes(content)
    os.utime(path, (mtime, mtime))


def test_serves_newest_capture_not_fixed_name(client):
    http, shots = client
    _write(shots / "screen_analysis.jpg", b"old-jpeg", 1_700_000_000)
    _write(shots / "capture_new.png", b"new-png", 1_700_000_100)
    resp = http.get("/api/vision/latest-screen")
    assert resp.status_code == 200
    assert resp.content == b"new-png"
    assert resp.headers["content-type"] == "image/png"


def test_no_captures_is_404(client):
    http, _ = client
    assert http.get("/api/vision/latest-screen").status_code == 404
