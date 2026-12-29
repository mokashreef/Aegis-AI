"""Asking for Chrome must not launch Drive just for sharing "google"."""

from aegis_core.automation.app_finder import AppCandidate, AppFinder


def _finder(monkeypatch, names):
    finder = AppFinder()
    finder._index = [AppCandidate(name=n, target=n + ".exe", source="test")
                     for n in names]
    monkeypatch.setattr(finder, "refresh_index", lambda *a, **k: None)
    return finder


def test_partial_overlap_does_not_launch_sibling(monkeypatch):
    finder = _finder(monkeypatch, ["Google Drive"])
    assert finder.find_app("google chrome") is None


def test_word_order_variant_still_matches(monkeypatch):
    finder = _finder(monkeypatch, ["Google Chrome"])
    match = finder.find_app("chrome google")
    assert match and match["name"] == "Google Chrome"


def test_exact_name_still_matches(monkeypatch):
    finder = _finder(monkeypatch, ["Google Drive", "Google Chrome"])
    match = finder.find_app("google chrome")
    assert match and match["name"] == "Google Chrome"
