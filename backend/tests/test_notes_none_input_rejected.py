"""Notes tools must reject None/non-string input with the Arabic error.

Regression: append_daily_note(None) and search_notes(None) raised
AttributeError on .strip()/.lower() instead of returning the existing
"empty note / write a search term" errors -- exactly what an LLM tool
call with a null argument produces.
"""

from aegis_core.automation.notes_manager import NotesManager


def test_append_none_or_non_string_is_rejected():
    for bad in (None, 123, ["note"]):
        result = NotesManager.append_daily_note(bad)
        assert result["success"] is False
        assert "error" in result


def test_search_none_or_non_string_is_rejected():
    for bad in (None, 123):
        result = NotesManager.search_notes(bad)
        assert result["success"] is False
        assert result["matches"] == []
