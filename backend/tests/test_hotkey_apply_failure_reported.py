"""POST /desktop/hotkey must not claim success when live registration
failed: the setting is saved, but the old shortcut is still the active
one and the user has to hear that."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core import settings_service
from aegis_core.api import routes as routes_module
from aegis_core.desktop.hotkey import hotkey_manager


def _client(monkeypatch, apply_report):
    monkeypatch.setattr(
        settings_service,
        "update_settings",
        lambda updates: {"apply_report": apply_report},
    )
    monkeypatch.setattr(hotkey_manager, "current_hotkey", "Alt+Space")
    app = FastAPI()
    app.include_router(routes_module.router, prefix="/api")
    return TestClient(app)


def test_apply_failure_is_reported_not_fake_success(monkeypatch):
    client = _client(monkeypatch, {
        "applied": [],
        "errors": {"global_hotkey": "تعذر تسجيل الاختصار العام على هذا الجهاز؛ انحفظ وسيُجرَّب عند إعادة التشغيل."},
    })
    resp = client.post("/api/desktop/hotkey", json={"hotkey": "Ctrl+Shift+A"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert data["saved"] is True
    assert data["hotkey"] == "Alt+Space"  # still the active one
    assert data["requested_hotkey"] == "Ctrl+Shift+A"
    assert "تعذر تسجيل" in data["message"]


def test_apply_success_still_reports_success(monkeypatch):
    client = _client(monkeypatch, {"applied": ["global_hotkey"], "errors": {}})
    resp = client.post("/api/desktop/hotkey", json={"hotkey": "Ctrl+Shift+A"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["saved"] is True
