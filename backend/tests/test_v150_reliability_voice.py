"""v1.5.0: core reliability + Arabic voice (Mohammad's v1.4.0 report)."""

from pathlib import Path

from aegis_core.voice.tts import detect_text_language, voice_for_text

ROOT = Path(__file__).resolve().parents[2]


def test_arabic_reply_gets_arabic_voice():
    assert detect_text_language("افتح موقع كود التطور") == "ar"
    assert voice_for_text("تم فتح الموقع بنجاح").startswith("ar-")


def test_english_reply_gets_english_voice():
    assert voice_for_text("Opened the website for you").startswith("en-")


def test_requested_voice_never_overrides_text_language():
    # Arabic text with an English voice configured must still speak Arabic.
    assert voice_for_text("مرحبا محمد", "en-US-AriaNeural").startswith("ar-")
    assert voice_for_text("Hello Mohammad", "ar-JO-TaimNeural").startswith("en-")
    # Matching requested voice is honoured.
    assert voice_for_text("مرحبا", "ar-SA-HamedNeural") == "ar-SA-HamedNeural"


def test_edge_tts_ships_in_light_core():
    req = (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    assert "edge-tts" in req
    sidecar = (ROOT / "scripts" / "build_sidecar.py").read_text(encoding="utf-8")
    assert '"--exclude-module",\n        "edge_tts"' not in sidecar


def test_supervisor_replaces_stale_core_and_retries():
    lib = (ROOT / "apps/desktop-ui/src-tauri/src/lib.rs").read_text(encoding="utf-8")
    assert "kill_stale_core" in lib
    assert "child.is_none() && !core_healthy" in lib
