"""Quick actions: an empty label must fall back to the filled one.

Validation accepts an action when either title or title_ar is
non-empty, but the cleaning only fell back when a label was not a
string at all. {"title": "", "title_ar": "فتح يوتيوب"} therefore
persisted a blank English button label (and vice versa).
"""

import pytest

from aegis_core.settings_service import validate_settings


@pytest.mark.parametrize("action,expected", [
    (
        {"id": "yt", "title": "", "title_ar": "فتح يوتيوب", "command": "افتح يوتيوب"},
        ("فتح يوتيوب", "فتح يوتيوب"),
    ),
    (
        {"id": "yt", "title": "   ", "title_ar": "فتح يوتيوب", "command": "افتح يوتيوب"},
        ("فتح يوتيوب", "فتح يوتيوب"),
    ),
    (
        {"id": "yt", "title": "Open YouTube", "title_ar": "", "command": "open youtube"},
        ("Open YouTube", "Open YouTube"),
    ),
    (
        {"id": "yt", "title": "Open YouTube", "title_ar": "فتح يوتيوب",
         "command": "افتح يوتيوب"},
        ("Open YouTube", "فتح يوتيوب"),
    ),
])
def test_empty_quick_action_label_falls_back(action, expected):
    cleaned = validate_settings({"quick_actions": [action]})
    saved = cleaned["quick_actions"][0]
    assert (saved["title"], saved["title_ar"]) == expected
