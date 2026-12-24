"""Second-pass regressions from the 2026-12-24 Linux user test.

The GUI did render this time (extracted AppImage under Xvfb, Mesa
software rendering). What it showed: wake-word toggle with no
microphone hung/misreported, Windows-ism defaults on Linux, the core
orphaned when the shell got SIGTERM, /health returning UI HTML, and
the raw provider id "pollinations_fallback" in the UI (frontend label
fix; covered here only where the core is involved).
"""

import time
from unittest.mock import patch

from aegis_core.memory.session_manager import DEFAULT_USER_PREFERENCES
from aegis_core.voice import wake_word as ww


def _listener(tmp_path):
    engine = ww.WakeWordEngine(models_dir=tmp_path)
    return ww.WakeWordListener(engine=engine)


# --- Wake word with no microphone: prompt, honest error ------------------

def test_wake_start_fails_promptly_without_microphone(tmp_path):
    listener = _listener(tmp_path)
    with patch.object(ww, "SOUNDDEVICE_AVAILABLE", True), patch.object(
        ww, "microphone_available", return_value=False
    ), patch.object(
        listener.engine, "load_models", side_effect=AssertionError("must not download")
    ):
        started = time.monotonic()
        assert listener.start() is False
        assert time.monotonic() - started < 2.0
    status = listener.get_status()
    assert status["is_running"] is False
    assert "ميكروفون" in (status["last_error_ar"] or "")
    assert "microphone" in (status["last_error_en"] or "").lower()


def test_wake_status_not_available_without_microphone(tmp_path):
    listener = _listener(tmp_path)
    with patch.object(ww, "VOICE_STACK_AVAILABLE", True), patch.object(
        ww, "SOUNDDEVICE_AVAILABLE", True
    ), patch.object(ww, "microphone_available", return_value=False):
        status = listener.get_status()
    assert status["available"] is False
    assert status["microphone_available"] is False
    assert "ميكروفون" in status["reason_ar"]


def test_wake_toggle_off_clears_starting_state(tmp_path):
    listener = _listener(tmp_path)
    listener._starting = True
    listener._desired_enabled = False
    status = listener.get_status()
    assert status["state"] == "disabled"
    assert status["starting"] is False


def test_wake_enable_requeues_after_off_on_during_start(tmp_path):
    """Off->on while a start is in flight must not leave it stuck off."""
    listener = _listener(tmp_path)
    calls = []

    def fake_start():
        calls.append(1)
        listener._is_running = True
        return True

    with patch.object(listener, "start", side_effect=fake_start):
        listener.set_enabled(True)  # spawns start thread
        listener.set_enabled(False)  # cancels it (generation bump)
        listener.set_enabled(True)  # ignored while _starting, must requeue
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not listener.is_running():
            time.sleep(0.05)
    assert listener.is_running() is True
    assert calls


# --- Defaults carry no Windows-isms on a fresh install -------------------

def test_fresh_defaults_are_cross_platform():
    assert DEFAULT_USER_PREFERENCES["default_browser"] == "default"
    actions = DEFAULT_USER_PREFERENCES["quick_actions"]
    blob = " ".join(
        f"{a['title']} {a['title_ar']} {a['command']}" for a in actions
    ).lower()
    assert "comet" not in blob and "كومت" not in blob
    assert "chrome" not in blob and "كروم" not in blob
    assert "notepad" not in blob


def test_settings_snapshot_reports_platform():
    from aegis_core.settings_service import settings_snapshot

    snapshot = settings_snapshot()
    assert snapshot["platform"]


# --- /health alias + parent watchdog -------------------------------------

def test_health_alias_returns_json_not_ui_html():
    from fastapi.testclient import TestClient

    from aegis_core.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_parent_watchdog_helpers(monkeypatch):
    import os

    from aegis_core.main import _parent_pid_from_env, _pid_alive

    monkeypatch.delenv("AEGIS_PARENT_PID", raising=False)
    assert _parent_pid_from_env() == 0
    monkeypatch.setenv("AEGIS_PARENT_PID", "not-a-pid")
    assert _parent_pid_from_env() == 0
    monkeypatch.setenv("AEGIS_PARENT_PID", str(os.getpid()))
    assert _parent_pid_from_env() == os.getpid()
    assert _pid_alive(os.getpid()) is True
    assert _pid_alive(0) is False
