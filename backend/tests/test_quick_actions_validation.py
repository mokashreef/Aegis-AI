"""Broken quick actions must be rejected, not persisted as fake options."""

import pytest

from aegis_core.settings_service import SettingsValidationError, validate_settings


@pytest.mark.parametrize("actions", [
    [{"enabled": True}],
    [{"id": "a", "title": "A", "command": 123, "enabled": True}],
    [{"id": "a", "title": "A", "command": "x", "enabled": "yes"}],
    [
        {"id": "a", "title": "A", "command": "x"},
        {"id": "a", "title": "B", "command": "y"},
    ],
    [{"id": str(i), "title": "T", "command": "x"} for i in range(21)],
])
def test_broken_quick_actions_rejected(actions):
    with pytest.raises(SettingsValidationError):
        validate_settings({"quick_actions": actions})


def test_valid_quick_actions_cleaned():
    cleaned = validate_settings({"quick_actions": [
        {"id": " yt ", "title": "YouTube", "command": " افتح يوتيوب ",
         "enabled": True, "unexpected": "dropped"},
    ]})
    action = cleaned["quick_actions"][0]
    assert action["id"] == "yt"
    assert action["command"] == "افتح يوتيوب"
    assert action["title_ar"] == "YouTube"
    assert "unexpected" not in action
