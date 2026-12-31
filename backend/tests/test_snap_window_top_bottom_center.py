"""snap_window must honour top/bottom/center, not just left/right.

Regression: SnapWindowTool's schema advertises
left/right/top/bottom/maximize/restore/center and
move_window_to_monitor implements them all, but snap_window without a
monitor rejected top/bottom/center as an unknown direction.
"""

from types import SimpleNamespace

from aegis_core.automation import window_manager as wm
from aegis_core.automation.window_manager import WindowManager


class _FakeUser32:
    def __init__(self):
        self.moves = []

    def ShowWindow(self, hwnd, cmd):
        return 1

    def MonitorFromWindow(self, hwnd, flags):
        return 1

    def GetMonitorInfoW(self, handle, info):
        info.rcWork.left, info.rcWork.top = 0, 0
        info.rcWork.right, info.rcWork.bottom = 1920, 1040
        return 1

    def MoveWindow(self, hwnd, x, y, w, h, repaint):
        self.moves.append((hwnd, x, y, w, h))
        return 1


def _install(monkeypatch):
    fake = _FakeUser32()
    monkeypatch.setattr(wm.os, "name", "nt")
    # byref() is identity here so the fake receives the struct directly.
    monkeypatch.setattr(wm.ctypes, "byref", lambda obj: obj)
    monkeypatch.setattr(
        wm.ctypes, "windll", SimpleNamespace(user32=fake), raising=False
    )
    return fake


def test_snap_top_bottom_center(monkeypatch):
    fake = _install(monkeypatch)

    top = WindowManager.snap_window(side="top", hwnd=123)
    assert top["success"] is True
    assert top["action"] == "snap_top"
    assert top["bounds"] == {"x": 0, "y": 0, "w": 1920, "h": 520}

    bottom = WindowManager.snap_window(side="bottom", hwnd=123)
    assert bottom["success"] is True
    assert bottom["action"] == "snap_bottom"
    assert bottom["bounds"] == {"x": 0, "y": 520, "w": 1920, "h": 520}

    center = WindowManager.snap_window(side="center", hwnd=123)
    assert center["success"] is True
    assert center["bounds"] == {"x": 240, "y": 130, "w": 1440, "h": 780}

    assert fake.moves == [
        (123, 0, 0, 1920, 520),
        (123, 0, 520, 1920, 520),
        (123, 240, 130, 1440, 780),
    ]


def test_unknown_side_still_rejected(monkeypatch):
    _install(monkeypatch)
    result = WindowManager.snap_window(side="diagonal", hwnd=123)
    assert result["success"] is False
