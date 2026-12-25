"""v2.3.0: Windows user-test defects + free AYO-gap features.

Defects came from the published v2.2.1 Windows user test artifact
(run 51670300745): a cp1252 logging traceback on an Arabic note, and
OCR log shards read back as the "clearest content" on screen.
"""

import io
import logging
import sys
from unittest.mock import patch

import pytest
from PIL import Image

from aegis_core.automation.ayo_features import (
    VisualMemoryStore,
    parse_feature_command,
    persona_prompt,
    resolve_persona,
)
from aegis_core.automation.screen_capture import crop_region
from aegis_core.automation.screen_describe import build_summary, clean_ocr_lines
from aegis_core.config import settings
from aegis_core.mcp_server import handle_request
from aegis_core.settings_service import validate_settings
from aegis_core.utils.logger import setup_logger


def test_version_is_230():
    assert settings.app_version == "2.3.0"


def test_ocr_log_shards_never_reach_the_user():
    shards = ['"level" "IW', "Epi 7 -b3d599af2e", '{"level" • "I']
    assert clean_ocr_lines(shards) == []
    summary = build_summary("Aegis AI", shards)
    assert "أوضح محتوى ظاهر" not in summary
    assert "غير مقروء" in summary
    # Real prose still passes.
    assert clean_ocr_lines(["Type here to search", "الشهر الحالي"]) == [
        "Type here to search", "الشهر الحالي",
    ]


def test_arabic_logging_never_raises_on_cp1252(tmp_path):
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    with patch.object(sys, "stdout", stream), patch.object(sys, "stderr", stream):
        logger = setup_logger(name="aegis-test-cp1252", log_dir=tmp_path)
        for handler in logger.handlers:
            if isinstance(handler, logging.StreamHandler) and not isinstance(
                handler, logging.FileHandler
            ):
                handler.setStream(stream)
        logger.info("Appended note: '%s'", "اختبار ويندوز")
        for handler in logger.handlers:
            handler.flush()
    assert stream.encoding.lower().replace("-", "") == "utf8"
    assert "اختبار ويندوز" in (tmp_path / "aegis.log").read_text(encoding="utf-8")


def test_feature_command_parsing():
    assert parse_feature_command("فعّل وضع التخفي") == {"action": "incognito_on"}
    assert parse_feature_command("أوقف التخفي") == {"action": "incognito_off"}
    assert parse_feature_command("الشخصية إلى مبرمج") == {
        "action": "persona_set", "persona": "developer"}
    assert parse_feature_command("اعرض الشخصيات") == {"action": "persona_list"}
    assert parse_feature_command("احفظ setup شغل: افتح كروم ثم صوّر الشاشة")["action"] == "setup_save"
    assert parse_feature_command("شغّل setup شغل") == {"action": "setup_run", "name": "شغل"}
    assert parse_feature_command("تذكّر شاشتي") == {"action": "visual_remember"}
    assert parse_feature_command("شو بتتذكر عن شاشتي عن التقرير") == {
        "action": "visual_recall", "query": "التقرير"}
    assert parse_feature_command("صور أعلى الشاشة") == {
        "action": "region_capture", "region": "top"}
    assert parse_feature_command("اقرأ أسفل الشاشة") == {
        "action": "region_describe", "region": "bottom"}
    assert parse_feature_command("افتح كروم") is None


def test_personas_and_settings_validation():
    assert resolve_persona("معلم") == "teacher"
    assert "teacher" in persona_prompt("teacher")
    cleaned = validate_settings({
        "incognito_mode": True, "persona": "developer",
        "visual_memory_enabled": True,
    })
    assert cleaned["persona"] == "developer"
    with pytest.raises(Exception):
        validate_settings({"persona": "pirate"})


def test_visual_memory_store_roundtrip(tmp_path):
    store = VisualMemoryStore(db_path=tmp_path / "aegis.db")
    store.remember("تقرير - Excel", "أنت على نافذة تقرير.", ["الإجمالي الشهري"])
    assert store.recall("تقرير")[0]["title"] == "تقرير - Excel"
    assert store.recall("غير موجود") == []
    assert store.clear() == 1
    assert store.recall() == []


def test_region_crop_fractions():
    img = Image.new("RGB", (1000, 800))
    assert crop_region(img, "top").size == (1000, 400)
    assert crop_region(img, "bottom").size == (1000, 400)
    assert crop_region(img, "left").size == (500, 800)
    assert crop_region(img, "center").size == (500, 400)
    assert crop_region(img, None).size == (1000, 800)
    assert crop_region(img, "bogus").size == (1000, 800)


def test_mcp_server_protocol():
    init = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "aegis-ai"
    tools = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = [t["name"] for t in tools["result"]["tools"]]
    assert "aegis_version" in names and "aegis_visual_memory_search" in names
    call = handle_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "aegis_version", "arguments": {}},
    })
    assert "2.3.0" in call["result"]["content"][0]["text"]
    assert handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) == {}
    unknown = handle_request({"jsonrpc": "2.0", "id": 4, "method": "nope"})
    assert unknown["error"]["code"] == -32601


@pytest.mark.asyncio
async def test_incognito_persists_nothing():
    from aegis_core.agent.planner import AgentPlanner

    planner = AgentPlanner()
    memory = planner.memory
    import uuid

    session_id = f"test-incognito-v230-{uuid.uuid4().hex[:8]}"
    memory.update_preferences({"incognito_mode": True})
    try:
        events = [e async for e in planner.execute_task("شو اسمك؟", session_id)]
        assert any(e.get("type") == "stream_end" for e in events)
        assert memory.get_messages(session_id=session_id, limit=10) == []
        # Turning it off is itself a normal, saved exchange again.
        events = [e async for e in planner.execute_task("أوقف التخفي", session_id)]
        assert memory.get_all_preferences()["incognito_mode"] is False
    finally:
        memory.update_preferences({"incognito_mode": False})
