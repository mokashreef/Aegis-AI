"""TIMESTAMP columns must parse without the deprecated default converter."""

import warnings
from datetime import datetime

from aegis_core.memory.db import DatabaseEngine


def test_timestamp_columns_parse_without_deprecation_warning(tmp_path):
    engine = DatabaseEngine(db_path=tmp_path / "aegis.db")
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        with engine.get_connection() as conn:
            conn.execute(
                "INSERT INTO sessions (id, title) VALUES (?, ?);",
                ("s1", "test"),
            )
            row = conn.execute(
                "SELECT created_at FROM sessions WHERE id = ?;", ("s1",)
            ).fetchone()
    assert isinstance(row["created_at"], datetime)
