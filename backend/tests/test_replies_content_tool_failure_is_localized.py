"""Content-tool failures must be localized/scrubbed like other failures.

Regression: localize_tool_text returned early for every CONTENT_TOOLS
message, so a failed get_clipboard leaked raw English telemetry
(WinError, temp paths) to Arabic users, and Arabic errors to English
users. Successful content must still pass through untouched.
"""

from aegis_core.agent.replies import localize_tool_text


def test_successful_content_passes_through_untouched():
    text = "Meeting notes: WinError handling at 5pm"
    assert localize_tool_text(
        text, language="ar", tool_name="get_clipboard", success=True
    ) == text


def test_content_tool_failure_is_scrubbed_for_arabic_user():
    result = localize_tool_text(
        "Clipboard unavailable: WinError 5 at C:\\Users\\x\\AppData\\Temp\\y",
        language="ar",
        tool_name="get_clipboard",
        success=False,
    )
    assert "WinError" not in result
    assert "Temp" not in result
    assert result == "ما قدرت أنفّذ الطلب على هذا الجهاز."


def test_content_tool_failure_is_localized_for_english_user():
    result = localize_tool_text(
        "تعذر قراءة الحافظة الآن.",
        language="en",
        tool_name="get_clipboard",
        success=False,
    )
    assert result == "I could not complete that on this device."
