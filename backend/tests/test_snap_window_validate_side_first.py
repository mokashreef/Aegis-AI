"""Unknown snap side must be rejected without touching the window.

Regression: snap_window rejected an unknown side only at the end,
after ShowWindow(SW_RESTORE) had un-maximized the window; an empty
side did the same and a non-string side crashed on .lower().
"""

from types import SimpleNamespace

import pytest

from aegis_core.automation import window_manager as wm
from aegis_core.automation.window_manager import WindowManager


class _FakeUser32:
    def __init__(self):
        self.show_calls = []
        self.move_calls = []

    def ShowWindow(self, hwnd, cmd):
        self.show_calls.append((hwnd, cmd))
        return 1

    def MoveWindow(self, hwnd, x, y, w, h, repaint):
        self.move_calls.append((hwnd, x, y, w, h))
        return 1


def _install(monkeypatch):
    fake = _FakeUser32()
    monkeypatch.setattr(wm.os, "name", "nt")
    monkeypatch.setattr(
        wm.ctypes, "windll", SimpleNamespace(user32=fake), raising=False
    )
    return fake


@pytest.mark.parametrize("side", ["", "diagonal", 123, None])
def test_unknown_snap_side_does_not_touch_window(monkeypatch, side):
    fake = _install(monkeypatch)
    result = WindowManager.snap_window(side=side, hwnd=42)
    assert result["success"] is False
    assert fake.show_calls == []
    assert fake.move_calls == []


def test_unknown_snap_side_with_monitor_does_not_touch_window(monkeypatch):
    fake = _install(monkeypatch)
    result = WindowManager.snap_window(side="", hwnd=42, monitor=2)
    assert result["success"] is False
    assert fake.show_calls == []
    assert fake.move_calls == []
