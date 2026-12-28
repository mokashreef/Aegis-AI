"""get_messages(limit=N) must return the latest N messages.

The planner injects get_messages(limit=12) as conversational history;
with ORDER BY id ASC LIMIT the context was pinned to the first 12
messages of a session forever.
"""

import tempfile
from pathlib import Path

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager


def _manager(tmpdir):
    engine = DatabaseEngine(db_path=Path(tmpdir) / "test.db")
    return SessionManager(engine=engine)


def test_get_messages_returns_latest_window_chronologically():
    with tempfile.TemporaryDirectory() as tmpdir:
        mgr = _manager(tmpdir)
        session_id = mgr.create_session(title="long")
        for i in range(15):
            mgr.add_message(session_id=session_id, role="user", content=f"m{i}")

        msgs = mgr.get_messages(session_id=session_id, limit=12)
        assert [m["content"] for m in msgs] == [f"m{i}" for i in range(3, 15)]


def test_get_messages_under_limit_returns_all():
    with tempfile.TemporaryDirectory() as tmpdir:
        mgr = _manager(tmpdir)
        session_id = mgr.create_session(title="short")
        for i in range(3):
            mgr.add_message(session_id=session_id, role="user", content=f"m{i}")

        msgs = mgr.get_messages(session_id=session_id, limit=12)
        assert [m["content"] for m in msgs] == ["m0", "m1", "m2"]
