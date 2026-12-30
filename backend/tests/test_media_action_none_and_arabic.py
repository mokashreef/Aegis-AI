"""execute_action must survive None and understand Arabic action names.

Regression: action.lower() raised AttributeError for None (an LLM
tool call with action=null), and the Arabic names its own error
message advertises (التالي، السابق، إيقاف) were rejected as unknown
because only English aliases were accepted.
"""

from unittest.mock import patch

from aegis_core.automation.media_manager import MediaManager, media_manager


def test_none_action_returns_error_not_crash():
    result = media_manager.execute_action(None)
    assert result["success"] is False
    assert "error" in result


def test_arabic_action_names_dispatch():
    with patch.object(MediaManager, "_send_media_key", return_value=True):
        assert media_manager.execute_action("التالي")["action"] == "next"
        assert media_manager.execute_action("السابق")["action"] == "previous"
        assert media_manager.execute_action("إيقاف")["action"] == "stop"
        assert media_manager.execute_action("تشغيل")["action"] == "play_pause"
