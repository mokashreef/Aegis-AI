"""Overlay must center on a secondary monitor with negative coordinates."""

from aegis_core.desktop import window


class _FakeUser32:
    def __init__(self, left, top, right, bottom):
        self._rect = (left, top, right, bottom)

    def GetCursorPos(self, pt):
        pt.x, pt.y = self._rect[0] + 100, self._rect[1] + 100
        return 1

    def MonitorFromPoint(self, pt, flags):
        return 1

    def GetMonitorInfoW(self, handle, mi):
        left, top, right, bottom = self._rect
        mi.rcWork.left, mi.rcWork.top = left, top
        mi.rcWork.right, mi.rcWork.bottom = right, bottom
        return 1


def test_bounds_on_left_and_above_monitors(monkeypatch):
    # byref() is identity here so the fake receives the structs directly.
    monkeypatch.setattr(window.ctypes, "byref", lambda obj: obj)

    # Monitor left of primary: work area x in [-1920, 0), height 1040.
    monkeypatch.setattr(window, "user32", _FakeUser32(-1920, 0, 0, 1040))
    bounds = window.get_active_monitor_bounds(width=760, height=620)
    assert bounds == {"x": -1340, "y": 105, "width": 760, "height": 620}

    # Monitor above primary: work area y in [-1080, 0), width 1920.
    monkeypatch.setattr(window, "user32", _FakeUser32(0, -1080, 1920, 0))
    bounds = window.get_active_monitor_bounds(width=760, height=620)
    assert bounds == {"x": 580, "y": -965, "width": 760, "height": 620}
