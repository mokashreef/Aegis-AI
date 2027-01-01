"""Malformed volume/brightness arguments must not crash or step by 1.

Regression: action.lower() / level > 0 crashed on non-string
action or string level, and level=True became a 1-step adjustment.
"""

import asyncio
from types import SimpleNamespace

import pytest

from aegis_core.automation import system_tools as st
from aegis_core.automation.system_tools import (
    BrightnessControlTool,
    VolumeControlTool,
)


def _forbid_managers(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("manager must not be called")

    fake = SimpleNamespace(
        set_volume=forbidden,
        change_volume=forbidden,
        mute=forbidden,
        unmute=forbidden,
        get_status=forbidden,
        set_brightness=forbidden,
        adjust_brightness=forbidden,
        get_brightness=forbidden,
    )
    monkeypatch.setattr(st, "volume_manager", fake)
    monkeypatch.setattr(st, "brightness_manager", fake)


@pytest.mark.parametrize(
    "tool,action,level",
    [
        (VolumeControlTool, 123, 0),
        (VolumeControlTool, "increase", "50"),
        (VolumeControlTool, "increase", True),
        (BrightnessControlTool, 123, 0),
        (BrightnessControlTool, "increase", "50"),
        (BrightnessControlTool, "increase", True),
    ],
)
def test_malformed_arguments_rejected(monkeypatch, tool, action, level):
    _forbid_managers(monkeypatch)
    result = asyncio.run(tool().execute(action=action, level=level))
    assert result.success is False
