"""v2.2.0 QA sweep regressions — generic fixes, no user-specific data.

Covers the defects found in two minutes of real use: unknown personal
site names, simple questions reaching the model, Arabic-spoken app
names, «محادثة جديدة» treated as an app, broken installer, technical
data in bubbles, TTS first-word cut, wake-word flapping.
"""
import asyncio

from aegis_core.agent.planner import AgentPlanner, _ui_action_for
from aegis_core.agent.replies import deterministic_reply, localize_tool_text
from aegis_core.automation.app_finder import AppFinder, transliterate_arabic
from aegis_core.automation.intent_router import IntentRouter, resolve_url_name
from aegis_core.config import settings


def test_version_220():
    assert settings.app_version == "2.2.1"


def test_no_hardcoded_personal_sites():
    # General public app: no individual's sites in the dictionary.
    assert resolve_url_name("كود التطور") is None
    assert resolve_url_name("يوتيوب") == "https://www.youtube.com"
    # User-defined favorites resolve (generic per-user setting).
    fav = {"موقعي الشخصي": "https://example.com/me"}
    assert resolve_url_name("موقعي الشخصي", favorites=fav) == "https://example.com/me"
    assert resolve_url_name("المبرمج والمهندس فلان") is None


def test_simple_questions_deterministic():
    for phrase in ["شو تاريخ اليوم", "شو التاريخ اليوم", "ايش تاريخ اليوم",
                   "كم تاريخ اليوم", "ما هو تاريخ اليوم"]:
        assert deterministic_reply(phrase, "ar"), phrase
    for phrase in ["شو اسمك", "ايش اسمك", "مين انت", "ما اسمك"]:
        assert "Aegis" in deterministic_reply(phrase, "ar"), phrase
    assert deterministic_reply("what's your name", "en")
    assert deterministic_reply("what's the date today", "en")
    assert deterministic_reply("شو الساعة", "ar")
    assert deterministic_reply("مرحبا", "ar")


def test_new_chat_is_ui_action_not_app():
    assert _ui_action_for("افتح لي محادثة جديدة") == "new_chat"
    assert _ui_action_for("ابدأ محادثة جديدة") == "new_chat"
    assert _ui_action_for("new chat") == "new_chat"
    assert _ui_action_for("امسح المحادثة") == "clear_chat"
    assert _ui_action_for("افتح كروم") is None


def test_arabic_spoken_app_transliteration():
    assert transliterate_arabic("انتيجرافيتي").replace(" ", "") in (
        "antyjrafyty", "antigrafity", "antyjrafity")
    finder = AppFinder()
    from aegis_core.automation.app_finder import AppCandidate
    cand = AppCandidate(name="Antigravity", target="Antigravity.exe", source="test")
    assert finder._score_similarity("انتيجرافيتي", cand) >= 60.0


def test_launch_never_executes_raw_text(monkeypatch):
    finder = AppFinder()
    finder._index = []
    finder._last_scan_time = 9999999999
    monkeypatch.setattr(finder, "refresh_index", lambda force=False: None)
    result = finder.launch("تطبيق غير موجود أبداً xyz")
    assert result["success"] is False
    assert "WinError" not in result["error"]


def test_localize_strips_raw_errors():
    out = localize_tool_text(
        "[WinError 2] The system cannot find the file specified: 'انتيجرافيتي'",
        language="ar", tool_name="launch_application", success=False)
    assert "WinError" not in out
    out2 = localize_tool_text(
        "Installer source file not found at: C:\\Users\\X\\AppData\\Local\\Temp\\scripts\\installer.cs",
        language="ar", success=False)
    assert "Temp" not in out2


def test_settings_contract():
    from aegis_core.settings_service import validate_settings
    assert validate_settings({"theme": "system"})["theme"] == "system"
    assert validate_settings({"stt_model": "small"})["whisper_model_size"] == "small"
    assert validate_settings({"tts_rate": "0%"})["tts_rate"] == "+0%"
    fav = validate_settings({"favorite_sites": {"موقعي": "https://example.com"}})
    assert fav["favorite_sites"]["موقعي"] == "https://example.com"


def test_tts_piper_never_reaches_edge(monkeypatch):
    from aegis_core.voice import tts as tts_mod
    seen = {}

    class FakeCommunicate:
        def __init__(self, text, voice, rate=None):
            seen["voice"] = voice
        async def stream(self):
            yield {"type": "audio", "data": b"mp3bytes"}

    import types, sys
    fake = types.ModuleType("edge_tts")
    fake.Communicate = FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    monkeypatch.setattr(tts_mod, "edge_tts_available", lambda: True)
    engine = tts_mod.NeuralTTSEngine()
    audio = asyncio.run(engine.synthesize_to_bytes(
        "مرحبا كيف حالك اليوم", voice="piper-ar_JO-kareem-medium"))
    assert audio == b"mp3bytes"
    assert not seen["voice"].startswith("piper-")


def test_wake_word_toggle_cancels_pending_start(monkeypatch):
    from aegis_core.voice.wake_word import WakeWordListener
    listener = WakeWordListener()
    # No real microphone/model download in tests (CI has no PortAudio).
    monkeypatch.setattr(listener, "start", lambda: True)
    listener.set_enabled(True)
    listener.set_enabled(False)
    assert listener.desired_enabled is False
    assert listener.is_running() is False


def test_planner_simple_question_no_model():
    planner = AgentPlanner()

    async def collect():
        events = []
        async for e in planner.execute_task("شو اسمك", "s-v220"):
            events.append(e)
        return events

    events = asyncio.run(collect())
    end = [e for e in events if e["type"] == "stream_end"][-1]
    assert "Aegis" in end["full_content"]


def test_planner_unknown_site_suggests():
    planner = AgentPlanner()

    async def collect():
        events = []
        async for e in planner.execute_task(
                "افتح موقع المبرمج والمهندس فلان الفلاني", "s-v220b"):
            events.append(e)
        return events

    events = asyncio.run(collect())
    end = [e for e in events if e["type"] == "stream_end"][-1]
    assert "ابحث" in end["full_content"] or "رابطه" in end["full_content"]
    assert not any(e["type"] == "tool_start" for e in events)
