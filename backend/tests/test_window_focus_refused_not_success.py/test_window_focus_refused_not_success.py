"""A refused SetForegroundWindow must not be reported as success.

focus_window() returns bool(SetForegroundWindow(...)), which Windows
refuses under foreground-stealing rules or for a stale hwnd.
focus_window_by_title discarded that result and always returned
success=True, so the user was told the window was brought forward
when nothing happened.
"""

from aegis_core.automation.window_manager import WindowManager


def _mock_windows(monkeypatch, focus_result):
    monkeypatch.setattr(
        WindowManager, "list_windows",
        staticmethod(lambda: [{"hwnd": 123, "title": "Editor"}]),
    )
    monkeypatch.setattr(
        WindowManager, "focus_window",
        staticmethod(lambda hwnd: focus_result),
    )


def test_refused_focus_is_not_success(monkeypatch):
    _mock_windows(monkeypatch, focus_result=False)
    result = WindowManager.focus_window_by_title("Editor")
    assert result["success"] is False
    assert result["hwnd"] == 123


def test_accepted_focus_still_succeeds(monkeypatch):
    _mock_windows(monkeypatch, focus_result=True)
    result = WindowManager.focus_window_by_title("Editor")
    assert result["success"] is True
    assert result["hwnd"] == 123
