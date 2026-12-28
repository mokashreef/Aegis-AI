"""A stale settings.json mirror must not revert newer DB preferences."""

from aegis_core.memory.db import DatabaseEngine
from aegis_core.memory.session_manager import SessionManager


def test_stale_settings_file_does_not_revert_db(tmp_path):
    db_path = tmp_path / "aegis.db"
    first = SessionManager(engine=DatabaseEngine(db_path))
    # DB newer than the mirror: same state as a failed/skipped mirror write.
    first.set_preference("theme", "light", sync_file=False)

    second = SessionManager(engine=DatabaseEngine(db_path))  # restart
    assert second.get_preference("theme") == "light"


def test_settings_file_seeds_fresh_db(tmp_path):
    db_path = tmp_path / "aegis.db"
    first = SessionManager(engine=DatabaseEngine(db_path))
    first.set_preference("theme", "light")  # mirrored to settings.json

    fresh_db = tmp_path / "fresh" / "aegis.db"
    fresh_db.parent.mkdir()
    (fresh_db.parent / "settings.json").write_text(
        (tmp_path / "settings.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    seeded = SessionManager(engine=DatabaseEngine(fresh_db))
    assert seeded.get_preference("theme") == "light"
