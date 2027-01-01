"""A cancelled reminder must never fire; a due one fires exactly once.

check_due_reminders used to SELECT active due rows, append them to
the alert list, then UPDATE unconditionally. A cancellation landing
between the SELECT and the UPDATE still alerted (and overwrote
'cancelled' with 'completed'); two app instances polling the same
database both alerted. The claim is now atomic: only the UPDATE
that flips active -> completed (rowcount == 1) may alert.
"""

import time
from contextlib import contextmanager

from aegis_core.automation.reminder_manager import ReminderManager
from aegis_core.memory.db import DatabaseEngine


def _insert_due(engine, reminder_id="r1"):
    with engine.get_connection() as conn:
        conn.execute(
            "INSERT INTO reminders (id, title, due_timestamp, due_time_str,"
            " duration_seconds, remind_type, status)"
            " VALUES (?, 'test', ?, 'now', 0, 'reminder', 'active')",
            (reminder_id, time.time() - 5),
        )


def _status(engine, reminder_id="r1"):
    with engine.get_connection() as conn:
        row = conn.execute(
            "SELECT status FROM reminders WHERE id = ?", (reminder_id,)
        ).fetchone()
    return row[0]


class _CancelOnClaimDB:
    """Cancels the reminder at the exact moment the claim UPDATE runs,
    simulating the user cancelling between SELECT and UPDATE."""

    def __init__(self, engine):
        self.engine = engine
        self.raced = False

    @contextmanager
    def get_connection(self):
        with self.engine.get_connection() as conn:
            yield _ConnProxy(conn, self)


class _ConnProxy:
    def __init__(self, conn, owner):
        self._conn = conn
        self._owner = owner

    def execute(self, sql, params=()):
        if (
            not self._owner.raced
            and "UPDATE reminders SET status = 'completed'" in sql
        ):
            self._owner.raced = True
            # The user's cancel lands first, on its own connection.
            with self._owner.engine.get_connection() as other:
                other.execute(
                    "UPDATE reminders SET status = 'cancelled'"
                    " WHERE id = ? AND status = 'active'",
                    (params[0],),
                )
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_cancelled_at_claim_moment_never_fires(tmp_path):
    engine = DatabaseEngine(db_path=tmp_path / "test.db")
    ReminderManager(db=engine)  # creates schema
    _insert_due(engine)

    mgr = ReminderManager(db=_CancelOnClaimDB(engine))
    assert mgr.check_due_reminders() == []
    assert _status(engine) == "cancelled"


def test_due_reminder_claimed_exactly_once(tmp_path):
    engine = DatabaseEngine(db_path=tmp_path / "test.db")
    mgr = ReminderManager(db=engine)
    _insert_due(engine)

    first = mgr.check_due_reminders()
    assert [item.id for item in first] == ["r1"]
    assert mgr.check_due_reminders() == []
    assert _status(engine) == "completed"
