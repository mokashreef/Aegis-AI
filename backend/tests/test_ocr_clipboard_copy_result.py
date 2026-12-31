"""extract_screen_text must not claim a clipboard copy that failed.

Regression: the set_text result was discarded and the reply always
said «نسخته إلى الحافظة كمان» with copied_to_clipboard echoing the
request, so a failed write left the user pasting stale content.
"""

from types import SimpleNamespace

import pytest

from aegis_core.automation import screen_ocr, system_tools
from aegis_core.automation.system_tools import ExtractScreenTextTool


class _FakeOCR:
    async def extract_text(self, lang=None):
        return {
            "success": True,
            "text": "نص الشاشة",
            "lines": ["نص الشاشة"],
            "line_count": 1,
            "word_count": 2,
            "language": "ar-SA",
            "latency_ms": 1.0,
        }


def _install(monkeypatch, set_text_result):
    monkeypatch.setattr(screen_ocr, "screen_ocr_engine", _FakeOCR())
    monkeypatch.setattr(
        system_tools,
        "ClipboardManager",
        SimpleNamespace(set_text=lambda text: set_text_result),
    )


@pytest.mark.asyncio
async def test_failed_copy_is_reported_honestly(monkeypatch):
    _install(monkeypatch, False)
    result = await ExtractScreenTextTool().execute(copy_to_clipboard=True)
    assert result.success is True
    assert result.data["copied_to_clipboard"] is False
    assert "نسخته إلى الحافظة" not in result.message
    assert "ما قدرت أنسخه إلى الحافظة" in result.message


@pytest.mark.asyncio
async def test_successful_copy_still_claimed(monkeypatch):
    _install(monkeypatch, True)
    result = await ExtractScreenTextTool().execute(copy_to_clipboard=True)
    assert result.data["copied_to_clipboard"] is True
    assert "نسخته إلى الحافظة كمان" in result.message
