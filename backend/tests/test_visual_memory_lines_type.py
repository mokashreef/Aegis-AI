"""Visual-memory lines: a string is text, None is not the word "None"."""

from aegis_core.automation.ayo_features import VisualMemoryStore


def test_string_lines_not_split_into_characters(tmp_path):
    store = VisualMemoryStore(db_path=tmp_path / "aegis.db")
    row = store.remember("t", "s", "hello world\nsecond line")
    assert row["lines"] == "hello world\nsecond line"


def test_non_string_lines_dropped(tmp_path):
    store = VisualMemoryStore(db_path=tmp_path / "aegis.db")
    row = store.remember("t", "s", ["ok", None, 123, "  ", "fine"])
    assert row["lines"] == "ok\nfine"
    assert store.remember("t", "s", None)["lines"] == ""
