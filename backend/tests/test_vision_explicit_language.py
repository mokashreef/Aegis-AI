"""Explicit language="en" must win in screen analysis.

The old expression OR-ed the query's Arabic script (and the empty-query
case) in unconditionally, so an English caller asking about an Arabic
screen — or asking with no query at all — got an Arabic analysis.
"""

from unittest.mock import AsyncMock, patch

from aegis_core.ai_runtime.vision_analyzer import ScreenVisionAnalyzer


async def _analyze(query, language):
    analyzer = ScreenVisionAnalyzer()
    captured = {}

    async def fake_synthesize(**kwargs):
        captured.update(kwargs)
        return "analysis"

    analyzer.inspect_desktop_context = lambda: {
        "foreground_window": "Chrome",
        "open_windows": ["Chrome"],
        "open_windows_count": 1,
    }
    analyzer.find_available_vision_model = AsyncMock(return_value=None)
    analyzer._synthesize_desktop_analysis = fake_synthesize

    with patch(
        "aegis_core.ai_runtime.vision_analyzer.ScreenCaptureEngine.capture",
        return_value={
            "success": True,
            "path": "shot.jpg",
            "base64": "",
            "width": 1920,
            "height": 1080,
            "latency_ms": 1.0,
        },
    ), patch(
        "aegis_core.automation.screen_ocr.screen_ocr_engine.extract_text",
        new=AsyncMock(return_value={"success": False, "text": "", "lines": []}),
    ):
        result = await analyzer.analyze_screen(query=query, language=language)
    assert result["success"] is True
    return captured


async def test_english_language_wins_over_arabic_query():
    captured = await _analyze("شو مكتوب بالشاشة؟", "en")
    assert captured["is_arabic"] is False


async def test_english_language_wins_for_empty_query():
    captured = await _analyze("", "en")
    assert captured["is_arabic"] is False
    assert captured["query"].startswith("Analyze what is on the screen")


async def test_auto_still_follows_arabic_query():
    captured = await _analyze("شو مكتوب بالشاشة؟", "auto")
    assert captured["is_arabic"] is True
