"""list_sessions must clamp limit like search_messages does.

Regression: the raw limit went straight into SQL, so limit=-1 meant
SQLite "unlimited" and dumped every session, while limit=None or a
non-numeric limit raised instead of falling back to the default.
"""

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager


def _manager(tmp_path):
    mgr = SessionManager(engine=DatabaseEngine(db_path=tmp_path / "test.db"))
    for i in range(3):
        mgr.create_session(title=f"s{i}")
    return mgr


def test_negative_limit_is_clamped_to_one(tmp_path):
    assert len(_manager(tmp_path).list_sessions(limit=-1)) == 1


def test_invalid_limit_falls_back_to_default(tmp_path):
    mgr = _manager(tmp_path)
    assert len(mgr.list_sessions(limit=None)) == 3
    assert len(mgr.list_sessions(limit="many")) == 3
    assert len(mgr.list_sessions(limit=True)) == 3
