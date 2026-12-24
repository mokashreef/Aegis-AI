"""v1.3.0 root-cause fixes from real Windows feedback."""

import asyncio
import pathlib

from aegis_core.automation.intent_router import IntentRouter
from aegis_core.automation.screen_capture import ScreenCaptureEngine
from aegis_core.automation.system_tools import OpenUrlTool

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_reddit_opens_directly_not_google_search():
    route = IntentRouter.classify_and_route("افتح لي موقع ريديت")
    assert route["arguments"]["url"] == "https://www.reddit.com"
    assert "google.com/search" not in route["arguments"]["url"]


def test_unknown_site_never_becomes_google_search():
    result = asyncio.run(OpenUrlTool().execute(url="موقع مجهول تماما"))
    assert result.success is False
    assert "google" not in (result.error or "").lower()


def test_screen_capture_failure_is_honest(monkeypatch):
    # Force in-process capture to fail; on non-Windows there is no
    # PowerShell fallback, so the result must be an honest failure,
    # never a simulated 1x1 "success" that invites hallucination.
    import importlib
    sc = importlib.import_module("aegis_core.automation.screen_capture")

    monkeypatch.setattr(sc, "_ensure_interactive_desktop", lambda: True)
    result = ScreenCaptureEngine.capture()
    if result.get("success"):
        assert not result.get("simulated")
        assert result.get("width", 0) > 1
    else:
        assert result["error"] == "screen_capture_failed"


def test_no_simulated_screenshot_in_source():
    src = (ROOT / "backend/aegis_core/automation/screen_capture.py").read_text(encoding="utf-8")
    assert "simulated_headless" not in src
    assert "-WindowStyle" in src and "Hidden" in src


def test_gui_launch_does_not_hide_window():
    src = (ROOT / "backend/aegis_core/automation/process_manager.py").read_text(encoding="utf-8")
    assert "wShowWindow" not in src


def test_powershell_calls_hidden():
    for rel in [
        "backend/aegis_core/automation/brightness_manager.py",
        "backend/aegis_core/voice/pipeline.py",
        "backend/aegis_core/automation/screen_capture.py",
    ]:
        src = (ROOT / rel).read_text(encoding="utf-8")
        if "powershell" in src:
            assert "WindowStyle" in src, rel
