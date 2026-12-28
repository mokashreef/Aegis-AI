"""Content-tool text is user content and must pass through untouched."""

from aegis_core.agent.replies import localize_tool_text


def test_clipboard_template_lookalike_is_untouched():
    assert localize_tool_text(
        "Brightness set to 50%.", "ar", "get_clipboard", True
    ) == "Brightness set to 50%."


def test_clipboard_telemetry_lookalike_is_untouched():
    text = "WinError 5 while reading /tmp/notes.txt"
    assert localize_tool_text(text, "ar", "get_clipboard", True) == text


def test_status_tool_still_localized():
    assert localize_tool_text(
        "Brightness set to 50%.", "ar", "control_brightness", True
    ) == "تم ضبط سطوع الشاشة على 50%."
