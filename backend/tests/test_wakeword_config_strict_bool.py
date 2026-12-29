"""enabled="false" must never turn the wake-word mic listener on."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aegis_core.api import routes as routes_module
from aegis_core import settings_service


def _client(monkeypatch, persisted):
    def fake_update_settings(updates):
        cleaned = settings_service.validate_settings(updates)
        persisted.update(cleaned)
        return {}

    monkeypatch.setattr(settings_service, "update_settings", fake_update_settings)
    monkeypatch.setattr(routes_module.wake_word_listener, "get_status",
                        lambda: {"is_running": False})
    app = FastAPI()
    app.include_router(routes_module.router)
    return TestClient(app)


def test_string_false_is_rejected_not_enabled(monkeypatch):
    persisted = {}
    resp = _client(monkeypatch, persisted).post(
        "/voice/wakeword/config", json={"enabled": "false"})
    assert resp.status_code == 400
    assert persisted == {}


def test_numeric_one_is_rejected(monkeypatch):
    persisted = {}
    resp = _client(monkeypatch, persisted).post(
        "/voice/wakeword/config", json={"enabled": 1})
    assert resp.status_code == 400
    assert persisted == {}


def test_real_false_persists_as_false(monkeypatch):
    persisted = {}
    resp = _client(monkeypatch, persisted).post(
        "/voice/wakeword/config", json={"enabled": False})
    assert resp.status_code == 200
    assert persisted == {"wake_word_enabled": False}
