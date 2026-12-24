"""v2.1.0 regressions: settings persist+apply+restart, wake word
toggle/sensitivity/honest Arabic limit, STT background/base/errors."""

import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from aegis_core.main import app
from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager, session_manager
from aegis_core.voice.stt import FasterWhisperEngine, STTUnavailableError
from aegis_core.voice.wake_word import WakeWordEngine, WakeWordListener


def test_settings_persist_across_restart(tmp_path):
    db_path = tmp_path / "aegis.db"
    first = SessionManager(engine=DatabaseEngine(db_path))
    first.update_preferences({
        "theme": "oled", "language": "ar", "wake_word_threshold": 0.7,
        "whisper_model_size": "tiny", "wake_word_enabled": True,
    })
    # Simulated restart: brand-new manager/engine over the same storage.
    second = SessionManager(engine=DatabaseEngine(db_path))
    prefs = second.get_all_preferences()
    assert prefs["theme"] == "oled"
    assert prefs["language"] == "ar"
    assert prefs["wake_word_threshold"] == 0.7
    assert prefs["whisper_model_size"] == "tiny"
    assert prefs["wake_word_enabled"] is True


def test_settings_api_validate_apply_and_snapshot():
    original = session_manager.get_all_preferences()
    with TestClient(app) as client:
        try:
            res = client.post("/api/settings", json={
                "tts_rate": "+10%", "wake_word_threshold": 0.7,
                "language": "ar", "auto_speak": True,
            })
            assert res.status_code == 200
            data = res.json()
            assert data["tts_rate"] == "+10%"
            assert data["tts_rate_active"] == "+10%"  # applied immediately
            assert data["wake_word_threshold"] == 0.7
            assert data["language"] == "ar"
            assert data["auto_speak"] is True
            assert set(data["apply_report"]["applied"]) >= {
                "tts_rate", "wake_word_threshold", "language", "auto_speak"}
            # Desired vs actual wake state are separate, honest fields.
            assert "wake_word_running" in data and "wake_word_state" in data
            assert data["stt_recommended_model"] == "base"
            assert any(o["id"] == "base" for o in data["stt_model_options"])

            # Unknown/fake options and invalid values are rejected.
            assert client.post("/api/settings", json={"fake_option": True}).status_code == 400
            assert client.post("/api/settings", json={"language": "fr"}).status_code == 400
            assert client.post("/api/settings", json={"wake_word_threshold": 5}).status_code == 400
            assert client.post("/api/settings", json={"tts_rate": "fast"}).status_code == 400
            assert client.post("/api/settings", json={"global_hotkey": "Banana+Nope"}).status_code == 400
            # Rejected values were not persisted.
            after = client.get("/api/settings").json()
            assert after["language"] == "ar"
            assert "fake_option" not in after
        finally:
            client.post("/api/settings", json={
                "tts_rate": original.get("tts_rate", "+0%"),
                "wake_word_threshold": original.get("wake_word_threshold", 0.55),
                "language": original.get("language", "auto"),
                "auto_speak": bool(original.get("auto_speak", False)),
            })


def test_wake_word_toggle_nonblocking_and_honest_state(tmp_path):
    listener = WakeWordListener(engine=WakeWordEngine(models_dir=tmp_path))
    status = listener.get_status()
    assert status["state"] == "disabled"
    assert status["enabled"] is False
    assert status["arabic_wake_word"]["available"] is False
    assert "push_to_talk" in status["arabic_wake_word"]["alternatives"]

    # Sensitivity is adjustable and clamped.
    assert listener.set_threshold(0.7) == 0.7
    assert listener.set_threshold(9) == 0.95
    assert listener.set_threshold(0.0) == 0.1

    # Enabling never blocks (model download/mic happen in background).
    with patch.object(listener, "start", return_value=False):
        start = time.perf_counter()
        status = listener.set_enabled(True)
        assert time.perf_counter() - start < 1.0
        assert status["desired_enabled"] is True
        assert status["state"] in ("starting", "error", "disabled")
    status = listener.set_enabled(False)
    assert status["desired_enabled"] is False
    assert status["is_running"] is False


def test_wake_word_config_api_persists_threshold():
    original = session_manager.get_preference("wake_word_threshold", 0.55)
    with TestClient(app) as client:
        try:
            res = client.post("/api/voice/wakeword/config",
                              json={"wake_word": "hey_jarvis", "confidence_threshold": 0.75})
            assert res.status_code == 200
            assert res.json()["confidence_threshold"] == 0.75
            assert session_manager.get_preference("wake_word_threshold") == 0.75
            bad = client.post("/api/voice/wakeword/config",
                              json={"confidence_threshold": 3})
            assert bad.status_code == 400
        finally:
            client.post("/api/voice/wakeword/config",
                        json={"wake_word": "hey_jarvis", "confidence_threshold": original})


def test_stt_status_background_and_base_recommendation():
    engine = FasterWhisperEngine(model_size="base")
    status = engine.get_status()
    assert status["stt_status"] == "not_started"
    assert status["progress_percent"] in (0.0, 100.0)
    assert status["recommended_model"] == "base"
    assert any(o.get("recommended_for_arabic") for o in status["model_options"])

    # Background load returns immediately even if load_model is slow.
    def slow_load():
        time.sleep(0.5)
        engine._state = "error"

    with patch.object(engine, "load_model", side_effect=slow_load):
        start = time.perf_counter()
        engine.start_background_load()
        assert time.perf_counter() - start < 0.2
    engine._background_thread.join(timeout=2)


def test_stt_transcribe_never_hangs_on_download(tmp_path):
    engine = FasterWhisperEngine(model_size="base")
    audio = tmp_path / "a.webm"
    audio.write_bytes(b"fake")
    with patch("aegis_core.voice.stt.stt_package_available", return_value=True), \
            patch.object(engine, "model_downloaded", return_value=False), \
            patch.object(engine, "start_background_load", return_value={}):
        start = time.perf_counter()
        with pytest.raises(STTUnavailableError) as excinfo:
            engine.transcribe_file_detailed(audio)
        assert time.perf_counter() - start < 1.0
    assert "بالخلفية" in excinfo.value.message_ar


def test_stt_set_model_validates_and_switches():
    engine = FasterWhisperEngine(model_size="tiny")
    with patch.object(engine, "start_background_load", return_value={"ok": True}):
        assert engine.set_model("base") == {"ok": True}
        assert engine.model_size == "base"
        with pytest.raises(ValueError):
            engine.set_model("huge-9000")


def test_transcribe_endpoint_arabic_errors_and_transcript():
    with TestClient(app) as client:
        empty = client.post("/api/voice/transcribe",
                            files={"file": ("a.webm", b"")}).json()
        assert empty["success"] is False
        assert "الميكروفون" in empty["error_ar"]
        assert empty["transcript"] == ""

        with patch(
            "aegis_core.voice.pipeline.voice_controller.transcribe_audio_file_detailed",
            new=AsyncMock(return_value={"text": "افتح يوتيوب", "language": "ar",
                                        "language_probability": 0.9, "duration": 1.2}),
        ):
            ok = client.post("/api/voice/transcribe",
                             files={"file": ("a.webm", b"audio-bytes")}).json()
        assert ok["success"] is True
        assert ok["transcript"] == "افتح يوتيوب"
        assert ok["text"] == "افتح يوتيوب"

        with patch(
            "aegis_core.voice.pipeline.voice_controller.transcribe_audio_file_detailed",
            new=AsyncMock(side_effect=STTUnavailableError(
                "موديل التعرف على الصوت عم يتجهز بالخلفية.", "Preparing.")),
        ):
            busy = client.post("/api/voice/transcribe",
                               files={"file": ("a.webm", b"audio-bytes")}).json()
        assert busy["success"] is False
        assert "بالخلفية" in busy["error_ar"]
        assert "stt_status" in busy
