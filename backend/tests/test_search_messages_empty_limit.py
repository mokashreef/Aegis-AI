"""search_messages("") must clamp limit and return JSON-safe rows.

The empty-query branch used raw int(limit): SQLite LIMIT -1 means
unlimited, so search_messages("", limit=-1) dumped the whole memory
(the search branch clamps to 1..200). It also returned dict(row),
leaving created_at as a datetime that json.dumps rejects.
"""

import json

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager


def _manager(tmp_path):
    engine = DatabaseEngine(db_path=tmp_path / "test.db")
    mgr = SessionManager(engine=engine)
    session_id = mgr.create_session(title="search")
    for i in range(3):
        mgr.add_message(session_id=session_id, role="user", content=f"m{i}")
    return mgr


def test_empty_query_negative_limit_is_clamped(tmp_path):
    mgr = _manager(tmp_path)
    results = mgr.search_messages("", limit=-1)
    assert len(results) == 1
    assert results[0]["content"] == "m2"


def test_empty_query_rows_are_json_safe(tmp_path):
    mgr = _manager(tmp_path)
    results = mgr.search_messages("", limit=10)
    assert len(results) == 3
    assert all(isinstance(r["created_at"], str) for r in results)
    json.dumps(results)


def test_search_branch_still_clamped(tmp_path):
    mgr = _manager(tmp_path)
    assert len(mgr.search_messages("m", limit=-1)) == 1
