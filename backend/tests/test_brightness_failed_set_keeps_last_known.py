"""A failed brightness set must not poison the cached level.

Regression: set_brightness stored the target in _last_known_brightness
before asking WMI, so after an honest failure (external monitor, no
WMI) get_brightness() reported the never-applied target as the current
brightness.
"""

import subprocess
from types import SimpleNamespace

import importlib

# import_module, not `from aegis_core.automation import brightness_manager`:
# the package exports a BrightnessManager singleton under that name.
bm = importlib.import_module("aegis_core.automation.brightness_manager")
from aegis_core.automation.brightness_manager import BrightnessManager


def _windows(monkeypatch, fake_run):
    # Fake the module's os/subprocess references only: mutating the real
    # os.name to "nt" breaks pathlib on POSIX (WindowsPath) inside pytest.
    monkeypatch.setattr(bm, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        bm, "subprocess",
        SimpleNamespace(run=fake_run, CREATE_NO_WINDOW=0,
                        DEVNULL=subprocess.DEVNULL),
    )
    monkeypatch.setattr(BrightnessManager, "_last_known_brightness", 40)


def test_no_wmi_failure_keeps_previous_level(monkeypatch):
    _windows(
        monkeypatch,
        lambda *a, **k: SimpleNamespace(stdout="NO_WMI", stderr="", returncode=0),
    )
    result = BrightnessManager.set_brightness(90)
    assert result["success"] is False
    assert BrightnessManager._last_known_brightness == 40
    # The fallback read must report the old level, not the failed target.
    assert BrightnessManager.get_brightness()["brightness"] == 40


def test_exception_failure_keeps_previous_level(monkeypatch):
    def boom(*a, **k):
        raise OSError("powershell missing")

    _windows(monkeypatch, boom)
    result = BrightnessManager.set_brightness(90)
    assert result["success"] is False
    assert BrightnessManager._last_known_brightness == 40


def test_successful_set_still_updates_level(monkeypatch):
    _windows(
        monkeypatch,
        lambda *a, **k: SimpleNamespace(stdout="OK", stderr="", returncode=0),
    )
    result = BrightnessManager.set_brightness(90)
    assert result["success"] is True
    assert BrightnessManager._last_known_brightness == 90
