"""% and _ in a visual-memory search are literals, not wildcards."""

from aegis_core.automation.ayo_features import VisualMemoryStore


def _store(tmp_path):
    store = VisualMemoryStore(tmp_path / "v.db")
    store.remember("Mail", "inbox summary", ["hello"])
    store.remember("Docs", "100% done_report", ["line"])
    store.remember("News", "headlines", ["story"])
    return store


def test_percent_is_literal(tmp_path):
    rows = _store(tmp_path).recall("%")
    assert [r["title"] for r in rows] == ["Docs"]


def test_underscore_is_literal(tmp_path):
    rows = _store(tmp_path).recall("_")
    assert [r["title"] for r in rows] == ["Docs"]


def test_negative_limit_is_clamped(tmp_path):
    assert len(_store(tmp_path).recall(limit=-1)) == 1
