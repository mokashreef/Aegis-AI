"""English users must not receive raw Arabic tool status sentences."""

from aegis_core.agent.replies import has_arabic, localize_tool_text


def test_arabic_status_localized_for_english():
    out = localize_tool_text("تم فتح كروم بنجاح", "en", "open_application", True)
    assert not has_arabic(out)
    out = localize_tool_text("ما لقيت التطبيق", "en", "open_application", False)
    assert not has_arabic(out)


def test_arabic_user_and_content_tools_unchanged():
    assert localize_tool_text("تم فتح كروم بنجاح", "ar", "open_application", True) \
        == "تم فتح كروم بنجاح"
    # Content-bearing tools pass user text through in either language.
    assert localize_tool_text("نص الحافظة", "en", "get_clipboard", True) == "نص الحافظة"
    assert localize_tool_text("Done, opened it.", "en", "open_application", True) \
        == "Done, opened it."
