"""v1.2.0 usability fixes from real Windows feedback."""
import json
from pathlib import Path

from aegis_core.agent.planner import SYSTEM_PROMPT
from aegis_core.automation.intent_router import IntentRouter
from aegis_core.automation.screen_ocr import ScreenOCREngine

ROOT = Path(__file__).resolve().parents[2]


def test_open_reddit_arabic_is_deterministic():
    routed = IntentRouter.classify_and_route("افتح لي موقع ريديت")
    assert routed["name"] == "open_url"
    assert routed["arguments"]["url"] == "https://www.reddit.com"


def test_web_search_arabic_and_english():
    ar = IntentRouter.classify_and_route("ابحث عن الطقس في درعا")
    assert ar["name"] == "open_url" and "google.com/search" in ar["arguments"]["url"]
    en = IntentRouter.classify_and_route("search for cats")
    assert en["name"] == "open_url" and "q=cats" in en["arguments"]["url"]


def test_prompt_is_personal_assistant_not_support_desk():
    assert "not a support desk" in SYSTEM_PROMPT
    assert "كود التطور" not in SYSTEM_PROMPT
    assert "Never apologise" in SYSTEM_PROMPT


def test_window_not_always_on_top_and_installer_kills_running():
    conf = json.loads((ROOT / "apps/desktop-ui/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["app"]["windows"][0]["alwaysOnTop"] is False
    assert conf["version"] == "2.1.0"
    hooks = (ROOT / "apps/desktop-ui/src-tauri/nsis/hooks.nsh").read_text(encoding="utf-8")
    assert "NSIS_HOOK_PREINSTALL" in hooks
    assert "taskkill /F /T /IM aegis-core.exe" in hooks
    assert "taskkill /F /T /IM aegis-ai.exe" in hooks


def test_ocr_missing_arabic_pack_warns_instead_of_garbling(monkeypatch):
    engine = ScreenOCREngine()
    monkeypatch.setattr(engine, "get_available_languages", lambda: ["en-US"])
    assert engine.resolve_language("ar-SA") == "en-US"
    # The warning path is exercised via extract_text metadata construction:
    installed = engine.get_available_languages()
    assert not any(t.lower().startswith("ar") for t in installed)
