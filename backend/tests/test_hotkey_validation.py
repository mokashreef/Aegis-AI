"""Global-hotkey validation must not accept keys used in normal typing.

Regression: validate_settings accepted bare keys ("A", "Space", "Enter",
"5") and Shift+key as the global hotkey. parse_hotkey_string requires no
modifiers for those, so the Windows low-level hook would summon the
overlay on every ordinary keypress.
"""

import pytest

from aegis_core.settings_service import SettingsValidationError, validate_settings



@pytest.mark.parametrize("hotkey", ["A", "Space", "Enter", "5", "Tab", "Shift+A", "Shift+Space"])
def test_bare_or_shift_only_hotkey_rejected(hotkey):
    with pytest.raises(SettingsValidationError):
        validate_settings({"global_hotkey": hotkey})


@pytest.mark.parametrize(
    "hotkey",
    ["Alt+Space", "Ctrl+Space", "Ctrl+Shift+A", "Alt+Shift+A", "Ctrl+Alt+Space", "Win+A"],
)
def test_modified_hotkey_accepted(hotkey):
    assert validate_settings({"global_hotkey": hotkey})["global_hotkey"] == hotkey


@pytest.mark.parametrize("hotkey", ["F4", "F9", "F12", "Ctrl+F4"])
def test_function_key_hotkey_accepted(hotkey):
    # F4/F9 are shipped presets (PRESET_HOTKEYS in desktop/hotkey.py).
    assert validate_settings({"global_hotkey": hotkey})["global_hotkey"] == hotkey
  
