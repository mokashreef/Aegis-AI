"""Returned preferences must not share mutable structures with the defaults."""

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import (
    DEFAULT_USER_PREFERENCES,
    SessionManager,
)


def test_get_all_preferences_does_not_share_mutable_defaults(tmp_path):
    manager = SessionManager(engine=DatabaseEngine(tmp_path / "aegis.db"))
    prefs = manager.get_all_preferences()
    prefs["quick_actions"][0]["enabled"] = False
    prefs["quick_actions"].append({"id": "x"})

    again = manager.get_all_preferences()["quick_actions"]
    assert again[0]["enabled"] is True
    assert all(action["id"] != "x" for action in again)
    assert DEFAULT_USER_PREFERENCES["quick_actions"][0]["enabled"] is True
