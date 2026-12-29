"""An empty title query must focus nothing.

"" in title is always True, so focus_window_by_title("") scored 90
against the first open window, passed the >= 50 threshold, and
focused an arbitrary window while reporting success.
"""

from aegis_core.automation.window_manager import WindowManager


def test_empty_query_focuses_nothing(monkeypatch):
    focused = []
    monkeypatch.setattr(
        WindowManager, "list_windows",
        staticmethod(lambda: [{"hwnd": 123, "title": "Editor"}]),
    )
    monkeypatch.setattr(
        WindowManager, "focus_window",
        staticmethod(lambda hwnd: focused.append(hwnd) or True),
    )

    for query in ("", "   "):
        result = WindowManager.focus_window_by_title(query)
        assert result["success"] is False
    assert focused == []


def test_real_query_still_focuses(monkeypatch):
    focused = []
    monkeypatch.setattr(
        WindowManager, "list_windows",
        staticmethod(lambda: [{"hwnd": 123, "title": "Editor"}]),
    )
    monkeypatch.setattr(
        WindowManager, "focus_window",
        staticmethod(lambda hwnd: focused.append(hwnd) or True),
    )

    result = WindowManager.focus_window_by_title("Editor")
    assert result["success"] is True
    assert focused == [123]
