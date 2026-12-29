"""Diagnostics must report screen readiness from the real result."""

from fastapi.testclient import TestClient

from aegis_core.automation.screen_capture import ScreenCaptureEngine
from aegis_core.main import app


def _ready(monkeypatch, result):
    monkeypatch.setattr(ScreenCaptureEngine, "capture",
                        classmethod(lambda cls, **kw: result))
    resp = TestClient(app).get("/api/system/diagnostics")
    assert resp.status_code == 200
    return resp.json()["screen_capture_ready"]


def test_failed_capture_reports_not_ready(monkeypatch):
    assert _ready(monkeypatch, {"success": False}) is False


def test_successful_capture_reports_ready(monkeypatch):
    assert _ready(monkeypatch, {"success": True}) is True
