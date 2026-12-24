"""v2.1.0 core regressions: fast non-blocking startup, natural Arabic
tool replies, screen summary, model pull, routines, chains."""

import asyncio
import base64
import io
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from aegis_core.agent.planner import AgentPlanner
from aegis_core.agent.replies import detect_language, localize_tool_text
from aegis_core.automation.routines import (
    RoutineStore,
    execute_steps_events,
    parse_chain,
    parse_routine_command,
)
from aegis_core.automation.screen_capture import make_thumbnail_base64
from aegis_core.automation.screen_describe import build_summary
from aegis_core.config import settings
from aegis_core.main import app
from aegis_core.plugins.base import ToolResult
from aegis_core.plugins.registry import PluginRegistry


def test_version_is_210():
    assert settings.app_version == "2.1.0"
    assert settings.whisper_model_size == "base"  # Arabic default


def test_health_fast_with_stt_status():
    with TestClient(app) as client:
        start = time.perf_counter()
        res = client.get("/api/health")
        elapsed = time.perf_counter() - start
    assert res.status_code == 200
    data = res.json()
    assert data["version"] == "2.1.0"
    assert data["ready"] is True
    assert data["stt_status"] in ("downloading", "loading", "ready", "error", "not_started")
    assert "stt_progress_percent" in data
    assert elapsed < 2.0


def test_screenshot_reply_never_raw_telemetry():
    raw = "Screenshot captured in 132.1ms (1920x1080)"
    assert localize_tool_text(raw, "ar", "capture_screen", True) == "تم، صوّرت الشاشة."
    assert localize_tool_text(raw, "en", "capture_screen", True) == "Done, I captured the screen."
    assert localize_tool_text("Brightness set to 70%.", "ar", "control_brightness", True) == \
        "تم ضبط سطوع الشاشة على 70%."
    # Unknown raw English action text must not reach an Arabic user.
    assert localize_tool_text("Something happened quickly.", "ar", "launch_application", True) == \
        "تم تنفيذ طلبك."
    # Content-bearing messages pass through.
    assert localize_tool_text("hello world", "ar", "get_clipboard", True) == "hello world"
    assert detect_language("صور الشاشة") == "ar"
    assert detect_language("take a screenshot") == "en"


def test_thumbnail_is_small_jpeg():
    img = Image.new("RGB", (1920, 1080), (30, 60, 90))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    thumb = make_thumbnail_base64(buf.getvalue())
    assert thumb.startswith("data:image/jpeg;base64,")
    decoded = Image.open(io.BytesIO(base64.b64decode(thumb.split(",", 1)[1])))
    assert decoded.width <= 480


def test_screen_summary_structured_and_grounded():
    summary = build_summary(
        "تقرير المبيعات - Microsoft Excel",
        ["الإجمالي 5000", "الشهر الحالي", "x" * 10, "a", "b", "c", "d"],
    )
    assert "Microsoft Excel" in summary
    assert "أوضح محتوى ظاهر" in summary
    assert "•" not in summary  # natural prose, no bullet dump
    assert build_summary("", []) == ""


@pytest.mark.asyncio
async def test_screen_describe_honest_failure_and_thumbnail():
    from aegis_core.automation import screen_describe

    with patch.object(screen_describe.screen_capture, "capture",
                      return_value={"success": False, "message": "تعذر التقاط صورة الشاشة."}):
        res = await screen_describe.describe_screen()
    assert res["success"] is False
    assert "ما قدرت أقرأ الشاشة" in res["error"]
    assert res["summary"] == ""


def test_routine_parse_and_store(tmp_path):
    assert parse_routine_command("احفظ روتين صباحي: افتح كروم ثم صوّر الشاشة")["action"] == "save"
    assert parse_routine_command("شغّل روتين صباحي") == {"action": "run", "name": "صباحي"}
    assert parse_routine_command("اعرض الروتينات")["action"] == "list"
    assert parse_routine_command("احذف روتين صباحي")["action"] == "delete"
    assert parse_routine_command("افتح كروم") is None

    store = RoutineStore(db_path=tmp_path / "aegis.db")
    saved = store.save("صباحي", ["افتح كروم", "صوّر الشاشة"])
    assert [s["tool_name"] for s in saved["steps"]] == ["launch_application", "capture_screen"]
    assert store.get("صباحي")["name"] == "صباحي"
    assert store.list()[0]["step_count"] == 2
    # Unknown commands are rejected, never saved as fake routines.
    with pytest.raises(ValueError):
        store.save("خربان", ["احكيلي نكتة طويلة"])
    assert store.get("خربان") is None
    assert store.delete("صباحي") is True
    assert store.get("صباحي") is None


def test_chain_requires_all_known_steps():
    steps = parse_chain("افتح كروم ثم صوّر الشاشة")
    assert [s["tool_name"] for s in steps] == ["launch_application", "capture_screen"]
    assert parse_chain("افتح كروم ثم احكيلي نكتة") is None
    assert parse_chain("افتح كروم") is None


class FakeRegistry(PluginRegistry):
    def __init__(self, results=None):
        super().__init__()
        self.calls = []
        self.results = results or {}

    def list_tools(self):
        return [{"name": "fake"}]

    def get(self, tool_name):
        return SimpleNamespace(risk_level=SimpleNamespace(value="mutating_safe"))

    async def execute_tool(self, tool_name, arguments, user_confirmed=False, language="ar"):
        self.calls.append(tool_name)
        success, message = self.results.get(tool_name, (True, "تم."))
        return ToolResult(success=success, message=message,
                          error=None if success else message, data={})


class FakeMemory:
    def __init__(self):
        self.messages = []

    def add_message(self, session_id, role, content):
        self.messages.append((role, content))

    def log_tool_execution(self, **kwargs):
        pass

    def get_messages(self, session_id, limit=12):
        return []


@pytest.mark.asyncio
async def test_chain_execution_plan_and_results():
    registry = FakeRegistry()
    planner = AgentPlanner(router=SimpleNamespace(), registry=registry, memory=FakeMemory())
    events = [e async for e in planner.execute_task("افتح كروم ثم صوّر الشاشة", "s1")]
    types = [e["type"] for e in events]
    assert "plan" in types
    assert types.count("tool_result") == 2
    end = [e for e in events if e["type"] == "stream_end"][0]
    assert len(end["plan"]) == 2
    assert [r["success"] for r in end["step_results"]] == [True, True]
    assert "خلصت كل الخطوات (2/2)" in end["full_content"]
    assert registry.calls == ["launch_application", "capture_screen"]


@pytest.mark.asyncio
async def test_routine_run_via_planner(tmp_path, monkeypatch):
    store = RoutineStore(db_path=tmp_path / "aegis.db")
    store.save("صباحي", ["افتح كروم", "صوّر الشاشة"])
    monkeypatch.setattr("aegis_core.automation.routines.get_routine_store", lambda: store)
    registry = FakeRegistry()
    planner = AgentPlanner(router=SimpleNamespace(), registry=registry, memory=FakeMemory())
    events = [e async for e in planner.execute_task("شغّل روتين صباحي", "s1")]
    end = [e for e in events if e["type"] == "stream_end"][0]
    assert "روتين «صباحي»" in end["full_content"]
    assert len(end["step_results"]) == 2

    events = [e async for e in planner.execute_task("شغّل روتين ما في", "s1")]
    end = [e for e in events if e["type"] == "stream_end"][0]
    assert "ما عندي روتين" in end["full_content"]


@pytest.mark.asyncio
async def test_dangerous_step_needs_confirmation_before_any_execution():
    steps = parse_chain("افتح كروم ثم اقفل الجهاز")
    assert steps and steps[1]["requires_confirmation"] is True
    registry = FakeRegistry()
    events = [e async for e in execute_steps_events(registry, steps, user_confirmed=False)]
    assert any(e["type"] == "confirmation_required" for e in events)
    assert registry.calls == []  # nothing ran before confirmation

    events = [e async for e in execute_steps_events(registry, steps, user_confirmed=True)]
    assert registry.calls == ["launch_application", "power_action"]


@pytest.mark.asyncio
async def test_failed_step_stops_chain():
    steps = parse_chain("افتح كروم ثم صوّر الشاشة")
    registry = FakeRegistry(results={"launch_application": (False, "ما قدرت أفتح كروم.")})
    events = [e async for e in execute_steps_events(registry, steps)]
    done = [e for e in events if e["type"] == "steps_done"][0]
    assert done["completed"] == 0
    assert len(done["results"]) == 1
    assert registry.calls == ["launch_application"]


@pytest.mark.asyncio
async def test_model_pull_background_progress_and_no_ollama():
    from aegis_core.ai_runtime.model_pull import ModelPullManager

    class FakeProvider:
        def __init__(self, running=True, models=None):
            self.running = running
            self.models = models or []

        async def probe_health(self, timeout_seconds=0.8):
            return {"server_running": self.running, "installed_on_host": self.running,
                    "models": self.models}

        async def pull_model_stream(self, model):
            yield {"percent": 40.0, "completed_bytes": 4, "total_bytes": 10}
            yield {"percent": 100.0, "completed_bytes": 10, "total_bytes": 10}

    manager = ModelPullManager(provider_factory=lambda: FakeProvider())
    started = await manager.start()
    assert started["started"] is True
    assert "بالخلفية" in started["message_ar"]
    await asyncio.sleep(0.05)
    assert manager.get_status()["status"] == "done"
    assert manager.get_status()["percent"] == 100.0

    manager2 = ModelPullManager(provider_factory=lambda: FakeProvider(running=False))
    res = await manager2.start()
    assert res["started"] is False
    assert "Ollama" in res["message_ar"]

    manager3 = ModelPullManager(
        provider_factory=lambda: FakeProvider(models=["qwen2.5:1.5b"]))
    res = await manager3.start()
    assert res["already_installed"] is True


def test_pollinations_arabic_instruction():
    from aegis_core.ai_runtime.base import LLMMessage
    from aegis_core.ai_runtime.pollinations_provider import _fallback_system_instruction

    ar = _fallback_system_instruction([LLMMessage(role="user", content="اشرح لي الجاذبية")])
    assert "بالعربية الطبيعية" in ar and "ماركداون" in ar
    en = _fallback_system_instruction([LLMMessage(role="user", content="Explain gravity")])
    assert "natural English" in en


def test_routines_api_roundtrip():
    with TestClient(app) as client:
        res = client.post("/api/routines", json={
            "name": "روتين اختبار v210", "commands": ["افتح كروم", "صوّر الشاشة"]})
        assert res.status_code == 200
        try:
            listing = client.get("/api/routines").json()
            assert any(r["name"] == "روتين اختبار v210" for r in listing["routines"])
            bad = client.post("/api/routines", json={
                "name": "خربان", "commands": ["احكيلي نكتة"]})
            assert bad.status_code == 400
        finally:
            client.delete("/api/routines/روتين اختبار v210")


def test_recommended_model_endpoint():
    with TestClient(app) as client:
        data = client.get("/api/models/recommended").json()
        assert data["recommended"]["id"] == "qwen2.5:1.5b"
        assert "عربي" in data["recommended"]["why_ar"]
        status = client.get("/api/models/recommended/pull/status").json()
        assert status["model"] == "qwen2.5:1.5b"


def test_screen_summary_filters_garbled_ocr_and_own_ui():
    """Regression (Mohammad screenshot): raw OCR dump must never reach user."""
    from aegis_core.automation.screen_describe import build_summary, clean_ocr_lines

    garbled = ["><", "م ٣", "English XA", "ه", "Aegis أنا مرحبا", "جاهز",
               "شاهين", "متصل", "المجدولة م", "بتيليجرام محمد رسائل",
               "الكبيرة للمباريات المباشرة كود كورة ة", "عالية وصول مز مهمه. قيقة"]
    cleaned = clean_ocr_lines(garbled)
    assert "><" not in cleaned and "ه" not in cleaned
    assert not any("Aegis" in ln or "شاهين" in ln or "متصل" in ln for ln in cleaned)
    summary = build_summary("Aegis AI", garbled)
    assert "•" not in summary and "><" not in summary
    assert "النافذة النشطة:" not in summary


def test_screen_summary_honest_when_unreadable():
    from aegis_core.automation.screen_describe import build_summary

    summary = build_summary("Chrome", ["><", "ه", "٣", "x"])
    assert "غير مقروء" in summary and "•" not in summary
