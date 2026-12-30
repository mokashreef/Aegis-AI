"""set_brightness must reject NaN/bool/string instead of acting on them.

Regression: clamped = max(0, min(100, percentage)) sat before any try, so
set_brightness("50") raised TypeError, set_brightness(True) set 1%, and
set_brightness(float("nan")) clamped to 100 -- an invalid level blasted
the display to maximum brightness (the volume manager got this fix in
PR #113; brightness did not).
"""

from aegis_core.automation import brightness_manager
from aegis_core.automation.brightness_manager import BrightnessManager


def _posix(monkeypatch):
    monkeypatch.setattr(brightness_manager.os, "name", "posix")
    monkeypatch.setattr(BrightnessManager, "_last_known_brightness", 70)


def test_invalid_levels_rejected_without_changing_state(monkeypatch):
    _posix(monkeypatch)
    for bad in (float("nan"), float("inf"), float("-inf"), "50", True, None, {}):
        result = BrightnessManager.set_brightness(bad)
        assert result["success"] is False, bad
    assert BrightnessManager._last_known_brightness == 70


def test_float_level_rounds_to_int_percent(monkeypatch):
    _posix(monkeypatch)
    result = BrightnessManager.set_brightness(50.6)
    assert result["success"] is True
    assert result["brightness"] == 51


def test_invalid_delta_rejected(monkeypatch):
    _posix(monkeypatch)
    for bad in (float("nan"), "10", True, None):
        result = BrightnessManager.adjust_brightness(bad)
        assert result["success"] is False, bad
    assert BrightnessManager._last_known_brightness == 70
    assert BrightnessManager.adjust_brightness(10)["brightness"] == 80
