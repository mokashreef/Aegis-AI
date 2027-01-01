"""Unknown move side must be rejected without touching the window.

Regression: move_window_to_monitor's final else branch centers and
resizes, so side="diagonal" (or "minimize" delegated from snap_window)
moved/resized the window and reported success; side=123 crashed on
.lower() after SW_RESTORE had already changed the window state.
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
    monkeypatch.setattr(
        WindowManager,
        "get_monitors",
        classmethod(lambda cls: [{
            "index": 2,
            "name": "Monitor 2 (Secondary)",
            "work_area": {"x": 1920, "y": 0, "w": 1920, "h": 1040},
        }]),
    )
    return fake


@pytest.mark.parametrize("side", ["diagonal", "minimize", 123])
def test_unknown_side_does_not_touch_window(monkeypatch, side):
    fake = _install(monkeypatch)
    result = WindowManager.move_window_to_monitor(2, side=side, hwnd=42)
    assert result["success"] is False
    assert fake.show_calls == []
    assert fake.move_calls == []
