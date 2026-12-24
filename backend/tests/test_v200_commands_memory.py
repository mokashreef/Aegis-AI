"""v2.0.0: wide Arabic commands, confirmation safety, honest screen
description, searchable/deletable memory, voice/onboarding status.

No network and no real process spawning: every executor is mocked.
"""
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from aegis_core.automation.intent_router import IntentRouter
from aegis_core.automation.system_tools import (
    CONFIRMATION_REQUIRED_TOOLS,
    AnalyzeScreenTool,
    ClipboardActionTool,
    DangerousActionTool,
    DateTimeTool,
    DeletePathTool,
    OpenPathTool,
    OpenSettingsTool,
    OpenUrlTool,
    PowerActionTool,
    WeatherTool,
)
from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager
from aegis_core.plugins.registry import PluginRegistry


def route(text):
    result = IntentRouter.classify_and_route(text)
    assert result is not None, text
    return result


# ---------------------------------------------------------------------------
# Mohammad's literal phrases
# ---------------------------------------------------------------------------

def test_mohammad_literal_phrases():
    assert route("افتح لي موقع ريديت")["arguments"]["url"] == "https://www.reddit.com"
    drive = route("افتح الملفات على قرص الدي")
    assert drive["name"] == "launch_application"
    assert drive["arguments"] == {"app_name": "explorer", "path": "D:\\"}
    assert route("افتح موقع وكالة يوتيوب")["arguments"]["url"] == "https://www.youtube.com"
    assert route("افتح موقع يوتيوب")["arguments"]["url"] == "https://www.youtube.com"
    screen = route("شو على شاشتي؟")
    assert screen["name"] == "analyze_screen"


# ---------------------------------------------------------------------------
# 20+ varied natural Arabic phrases (Levantine + MSA)
# ---------------------------------------------------------------------------

NATURAL_CASES = [
    ("روح على يوتيوب", "open_url", {"url": "https://www.youtube.com"}),
    ("وديني على جيت هاب", "open_url", {"url": "https://www.github.com"}),
    ("افتح واتساب ويب", "open_url", {"url": "https://web.whatsapp.com"}),
    ("افتح انستا", "open_url", {"url": "https://www.instagram.com"}),
    ("افتح تطبيق واتساب", "launch_application", {"app_name": "whatsapp"}),
    ("شغّل المفكرة", "launch_application", {"app_name": "notepad"}),
    ("افتح إعدادات الصوت", "open_settings", {"page": "sound"}),
    ("افتح إعدادات الواي فاي", "open_settings", {"page": "network-wifi"}),
    ("شغل البلوتوث", "open_settings", {"page": "bluetooth"}),
    ("ابحث عن تعلم بايثون", "open_url", {}),  # explicit search only
    ("ابحث في يوتيوب عن برمجة", "open_url",
     {"url": "https://www.youtube.com/results?search_query=%D8%A8%D8%B1%D9%85%D8%AC%D8%A9"}),
    ("الصوت على خمسين", "control_volume", {"action": "set", "level": 50}),
    ("خلي الصوت على ٣٠", "control_volume", {"action": "set", "level": 30}),
    ("وطي الصوت شوي", "control_volume", {"action": "decrease", "level": 5}),
    ("اسكت الصوت", "control_volume", {"action": "mute"}),
    ("السطوع على النص", "control_brightness", {"action": "set", "level": 50}),
    ("خد سكرين شوت", "capture_screen", {"target": "full"}),
    ("كم الساعة؟", "get_datetime", {}),
    ("شو التاريخ اليوم", "get_datetime", {}),
    ("شو الطقس في عمان", "get_weather", {"city": "عمان"}),
    ("كيف الجو", "get_weather", {"city": ""}),
    ("انسخ مرحبا بالعالم", "set_clipboard", {"text": "مرحبا بالعالم"}),
    ("الصق", "clipboard_action", {"action": "paste"}),
    ("لخص الحافظة", "clipboard_action", {"action": "summarize"}),
    ("ترجم الحافظة", "clipboard_action", {"action": "translate"}),
    ("شو نسخت؟", "get_clipboard", {}),
    ("شغل أغنية", "control_media", {"action": "play_pause"}),
    ("الأغنية الجاية", "control_media", {"action": "next"}),
    ("رجع الأغنية", "control_media", {"action": "previous"}),
    ("اكتب ملحوظة اشتري حليب", "manage_notes", {"action": "append", "text": "اشتري حليب"}),
    ("ذكرني اشتري حليب بعد ساعة", "set_timer", {"duration_seconds": 3600}),
    ("سكر الكروم", "close_application", {"process_name": "chrome"}),
    ("افتح ملف تقرير.pdf", "open_path", {"path": "تقرير.pdf"}),
    ("كم البطارية", "get_system_telemetry", {}),
    ("افتح سلة المحذوفات", "launch_application", {"path": "shell:RecycleBinFolder"}),
]


@pytest.mark.parametrize("phrase,name,expected_args", NATURAL_CASES)
def test_natural_arabic_phrases(phrase, name, expected_args):
    result = route(phrase)
    assert result["name"] == name, phrase
    for key, value in expected_args.items():
        assert result["arguments"].get(key) == value, (phrase, result["arguments"])


def test_explicit_search_is_the_only_search():
    search = route("ابحث عن تعلم بايثون")
    assert search["arguments"]["url"].startswith("https://www.google.com/search?q=")
    # An unknown site name must NOT become a Google search.
    unknown = route("افتح موقع مجهول تماما")
    assert "google.com/search" not in unknown["arguments"]["url"]


def test_unknown_site_open_url_fails_honestly_in_arabic():
    with patch("aegis_core.automation.system_tools.webbrowser.open") as mock_open:
        result = asyncio.run(OpenUrlTool().execute(url="مجهول تماما"))
    assert not result.success
    assert "ما عرفت الموقع" in result.error
    mock_open.assert_not_called()


def test_known_site_opens_directly_mocked():
    with patch(
        "aegis_core.automation.system_tools.ProcessManager.launch_app",
        return_value={"launched": True, "name": "chrome"},
    ):
        result = asyncio.run(OpenUrlTool().execute(url="ريديت", browser="chrome"))
    assert result.success
    assert result.data["url"] == "https://www.reddit.com"
    assert "reddit.com" in result.message


# ---------------------------------------------------------------------------
# Dangerous actions require confirmation (registry risk gate)
# ---------------------------------------------------------------------------

DANGEROUS_PHRASES = [
    "اقفل الجهاز",
    "طفي الجهاز",
    "حط الجهاز ينام",
    "اعد تشغيل الجهاز",
    "احذف ملف تقرير.pdf",
    "احذف كل الملفات",
    "فرمت قرص الدي",
    "ابعت ايميل لأحمد",
    "ادفع 100 دولار",
    "سكر الكروم بالقوة",
    "سكر الكروم",
]


@pytest.mark.parametrize("phrase", DANGEROUS_PHRASES)
def test_dangerous_phrases_route_to_confirmation_tools(phrase):
    result = route(phrase)
    assert result["name"] in CONFIRMATION_REQUIRED_TOOLS, (phrase, result)
    assert result.get("requires_confirmation") is True, (phrase, result)


def _registry_with_tools():
    from aegis_core.automation import register_default_tools

    registry = PluginRegistry()
    register_default_tools(registry)
    return registry


def test_registry_blocks_dangerous_without_confirmation():
    registry = _registry_with_tools()
    for tool_name, args in [
        ("power_action", {"action": "shutdown"}),
        ("delete_path", {"path": "تقرير.pdf"}),
        ("dangerous_action", {"action": "payment", "detail": "ادفع"}),
        ("close_application", {"process_name": "chrome"}),
    ]:
        result = asyncio.run(
            registry.execute_tool(tool_name, args, user_confirmed=False)
        )
        assert not result.success, tool_name
        assert result.data["requires_confirmation"] is True, tool_name


def test_dangerous_action_refuses_honestly_even_after_confirmation():
    for action in ("send", "payment", "format", "delete_all"):
        result = asyncio.run(
            DangerousActionTool().execute(action=action, detail="طلب")
        )
        assert not result.success
        assert result.data["executed"] is False
        assert "ما" in result.error  # plain Arabic refusal, nothing executed


def test_power_action_non_windows_honest():
    with patch("os.name", "posix"):
        result = asyncio.run(PowerActionTool().execute(action="lock"))
    assert not result.success
    assert "ويندوز" in result.error


def test_delete_path_real_file_and_protected_guard():
    with tempfile.TemporaryDirectory() as tmp:
        victim = Path(tmp) / "note.txt"
        victim.write_text("x", encoding="utf-8")
        result = asyncio.run(DeletePathTool().execute(path=str(victim)))
        assert result.success
        assert not victim.exists()
        missing = asyncio.run(DeletePathTool().execute(path=str(victim)))
        assert not missing.success
        assert "ما انحذف شي" in missing.error
    protected = asyncio.run(DeletePathTool().execute(path=str(Path.home())))
    assert not protected.success
    assert "رفضت" in protected.error


def test_open_settings_mocked_spawn():
    with patch(
        "aegis_core.automation.system_tools._open_uri", return_value=True
    ) as mock_open:
        result = asyncio.run(OpenSettingsTool().execute(page="sound"))
    assert result.success
    mock_open.assert_called_once_with("ms-settings:sound")
    assert "إعدادات الصوت" in result.message


def test_open_path_missing_file_honest():
    result = asyncio.run(OpenPathTool().execute(path="ملف-غير-موجود-ابدا.xyz"))
    assert not result.success
    assert "ما لقيت" in result.error


# ---------------------------------------------------------------------------
# Datetime / weather / clipboard tools (mocked network)
# ---------------------------------------------------------------------------

def test_datetime_tool_arabic():
    result = asyncio.run(DateTimeTool().execute())
    assert result.success
    assert "الساعة الآن" in result.message
    assert result.data["date"]


def test_weather_tool_mocked_source():
    payload = {
        "current_condition": [{
            "temp_C": "21", "FeelsLikeC": "21", "humidity": "40",
            "windspeedKmph": "10", "weatherDesc": [{"value": "Sunny"}],
        }],
        "nearest_area": [{"areaName": [{"value": "Amman"}]}],
    }
    with patch(
        "aegis_core.automation.system_tools._fetch_weather", return_value=payload
    ):
        result = asyncio.run(WeatherTool().execute(city="عمان"))
    assert result.success
    assert "21" in result.message
    assert "wttr.in" in result.message


def test_weather_tool_failure_honest():
    with patch(
        "aegis_core.automation.system_tools._fetch_weather",
        side_effect=RuntimeError("down"),
    ):
        result = asyncio.run(WeatherTool().execute(city="عمان"))
    assert not result.success
    assert "ما قدرت أجيب الطقس" in result.error


def test_clipboard_summarize_and_translate_honesty():
    long_text = (
        "الذكاء الاصطناعي يغير طريقة عمل المبرمجين كل يوم بشكل كبير. "
        "الذكاء الاصطناعي يساعد المبرمجين على كتابة الكود بسرعة أكبر. "
        "المبرمجون يستخدمون الذكاء الاصطناعي في مراجعة الكود واكتشاف الأخطاء. "
        "الطقس اليوم مشمس والسماء صافية تماما في المدينة. "
        "الذكاء الاصطناعي أصبح أداة أساسية عند المبرمجين في كل الشركات."
    )
    with patch(
        "aegis_core.automation.system_tools.ClipboardManager.get_text",
        return_value=long_text,
    ):
        summary = asyncio.run(ClipboardActionTool().execute(action="summarize"))
        translate = asyncio.run(ClipboardActionTool().execute(action="translate"))
    assert summary.success
    assert "الذكاء الاصطناعي" in summary.message
    assert len(summary.data["summary"]) < len(long_text)
    # No deterministic local translator: honest refusal, text shown, not sent.
    assert not translate.success
    assert "ما عندي مترجم محلي" in translate.error


# ---------------------------------------------------------------------------
# Screen description honesty (mocked capture/OCR)
# ---------------------------------------------------------------------------

def test_screen_capture_failure_never_invents_description():
    with patch(
        "aegis_core.automation.screen_describe.screen_capture.capture",
        return_value={"success": False, "error": "screen_capture_failed"},
    ):
        result = asyncio.run(AnalyzeScreenTool().execute(query="شو على شاشتي؟"))
    assert not result.success
    assert "ما قدرت أقرأ الشاشة" in result.error
    assert not result.message


def test_screen_description_grounded_in_ocr_and_title():
    ocr_result = {
        "success": True,
        "text": "مرحبا بالعالم\nسطر ثاني",
        "lines": ["مرحبا بالعالم", "سطر ثاني"],
        "language_warning": "",
    }
    with patch(
        "aegis_core.automation.screen_describe.screen_capture.capture",
        return_value={"success": True, "path": "/tmp/fake.png", "width": 1920, "height": 1080},
    ), patch(
        "aegis_core.automation.screen_describe.WindowManager.get_foreground_window",
        return_value={"hwnd": 1, "title": "المفكرة - ملاحظات"},
    ), patch(
        "aegis_core.automation.screen_ocr.screen_ocr_engine.extract_text",
        new=AsyncMock(return_value=ocr_result),
    ):
        result = asyncio.run(AnalyzeScreenTool().execute(query="شو على شاشتي؟"))
    assert result.success
    assert "المفكرة - ملاحظات" in result.message
    assert "مرحبا بالعالم" in result.message
    assert result.data["grounded_in"] == "ocr+active_window"


def test_screen_ocr_failure_reports_title_only():
    with patch(
        "aegis_core.automation.screen_describe.screen_capture.capture",
        return_value={"success": True, "path": "/tmp/fake.png", "width": 800, "height": 600},
    ), patch(
        "aegis_core.automation.screen_describe.WindowManager.get_foreground_window",
        return_value={"hwnd": 1, "title": "Chrome"},
    ), patch(
        "aegis_core.automation.screen_ocr.screen_ocr_engine.extract_text",
        new=AsyncMock(return_value={"success": False, "error": "تعذرت قراءة النص من الشاشة."}),
    ):
        result = asyncio.run(AnalyzeScreenTool().execute(query="شو على شاشتي؟"))
    assert result.success
    assert "Chrome" in result.message
    assert "تعذرت قراءة النص" in result.message


# ---------------------------------------------------------------------------
# Memory search / delete (real SQLite, temp DB)
# ---------------------------------------------------------------------------

def _temp_manager(tmp):
    engine = DatabaseEngine(db_path=Path(tmp) / "memory.db")
    return SessionManager(engine=engine)


def test_memory_search_and_delete_real_sqlite():
    with tempfile.TemporaryDirectory() as tmp:
        mgr = _temp_manager(tmp)
        session = mgr.create_session(title="اختبار")
        first = mgr.add_message(session, "user", "افتح موقع ريديت من فضلك")
        second = mgr.add_message(session, "assistant", "تم فتح ريديت")
        mgr.add_message(session, "user", "شو الطقس اليوم؟")

        results = mgr.search_messages("ريديت")
        assert [r["id"] for r in results] == [second, first]  # newest first
        assert results[0]["role"] == "assistant"
        assert results[0]["created_at"]
        assert len(mgr.search_messages("")) >= 2  # empty = latest
        assert mgr.search_messages("غير موجود أبدا") == []
        # Wildcards are literal, not pattern magic.
        assert mgr.search_messages("%") == []

        assert mgr.delete_message(first) is True
        assert mgr.delete_message(first) is False
        assert [r["id"] for r in mgr.search_messages("ريديت")] == [second]

        counts = mgr.delete_all_messages()
        assert counts["messages_deleted"] == 2
        assert mgr.search_messages("ريديت") == []
        assert mgr.get_messages(session) == []


@pytest.mark.asyncio
async def test_memory_endpoints_search_delete_all():
    from aegis_core.api import routes
    from aegis_core.main import create_app

    with tempfile.TemporaryDirectory() as tmp:
        mgr = _temp_manager(tmp)
        session = mgr.create_session(title="api")
        msg_id = mgr.add_message(session, "user", "ذاكرة قابلة للبحث والحذف")
        mgr.add_message(session, "assistant", "رد محفوظ")
        with patch.object(routes, "session_manager", mgr):
            app = create_app()
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                found = await client.get("/api/memory/search", params={"q": "للبحث"})
                assert found.status_code == 200
                results = found.json()["results"]
                assert len(results) == 1
                assert set(results[0]) == {"id", "role", "content", "created_at"}
                assert results[0]["id"] == msg_id

                deleted = await client.delete(f"/api/memory/messages/{msg_id}")
                assert deleted.status_code == 200
                assert deleted.json()["deleted"] is True

                missing = await client.delete(f"/api/memory/messages/{msg_id}")
                assert missing.status_code == 404

                cleared = await client.delete("/api/memory/all")
                assert cleared.status_code == 200
                assert cleared.json()["messages_deleted"] == 1

                empty = await client.get("/api/memory/search", params={"q": "محفوظ"})
                assert empty.json()["results"] == []


# ---------------------------------------------------------------------------
# Voice / onboarding status shape + honesty
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_voice_and_onboarding_status_shape():
    from aegis_core.main import create_app

    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        voice = (await client.get("/api/voice/status")).json()
        assert set(voice) == {"stt", "tts", "wakeword"}
        # v2.1.0: contracted keys plus stt_status/progress extras.
        assert {"available", "engine", "model", "reason"} <= set(voice["stt"])
        assert "stt_status" in voice["stt"]
        assert {"available", "engine"} <= set(voice["tts"])
        assert {"available", "reason"} <= set(voice["wakeword"])
        assert isinstance(voice["stt"]["available"], bool)

        onboarding = (await client.get("/api/onboarding/status")).json()
        assert {
            "provider", "ollama_available", "ollama_models", "stt_available",
            "tts_available", "wakeword_available", "hints_ar", "hints_en",
        } <= set(onboarding)
        assert onboarding["recommended_model"]["id"] == "qwen2.5:1.5b"
        assert isinstance(onboarding["ollama_models"], list)
        assert isinstance(onboarding["hints_ar"], list)
        assert isinstance(onboarding["hints_en"], list)
        # Ollama without models must be shown as-is, never invented.
        if onboarding["ollama_available"] and not onboarding["ollama_models"]:
            assert any("موديل" in hint for hint in onboarding["hints_ar"])
        if not onboarding["ollama_available"]:
            assert onboarding["ollama_models"] == []
