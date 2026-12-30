"""A hotkey key the parser cannot map must be rejected, not become Space.

Regression: validate_settings accepted any single alphanumeric character
as the hotkey key, so "Alt+ش" / "Alt+é" saved successfully -- but
parse_hotkey_string only knows VK_MAP (a-z, 0-9, named keys) and falls
back to VK_SPACE, silently registering Alt+Space instead.
"""

import pytest

from aegis_core.settings_service import SettingsValidationError, validate_settings


@pytest.mark.parametrize("hotkey", ["Alt+ش", "Alt+é", "Ctrl+ß", "Alt+٥"])
def test_unmappable_unicode_key_rejected(hotkey):
    with pytest.raises(SettingsValidationError):
        validate_settings({"global_hotkey": hotkey})


@pytest.mark.parametrize("hotkey", ["Alt+A", "Alt+5", "Ctrl+Shift+A", "F9"])
def test_mappable_key_still_accepted(hotkey):
    assert validate_settings({"global_hotkey": hotkey})["global_hotkey"] == hotkey
