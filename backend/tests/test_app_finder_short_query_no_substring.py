"""A 1-2 letter query must not substring-match an unrelated app.

Regression: _score_similarity returned 90+ whenever the query was a raw
substring of the candidate name, so find_app("ai") launched Paint
("ai" in "paint") and find_app("excel") launched an app named "X"
("x" in "excel") instead of reporting not-found.
"""

from aegis_core.automation.app_finder import AppCandidate, AppFinder


def _finder():
    finder = AppFinder()
    finder.refresh_index = lambda force=False: None
    finder._index = [
        AppCandidate(name="Paint", target="mspaint.exe", source="test"),
        AppCandidate(name="X", target="x.exe", source="test"),
        AppCandidate(
            name="Visual Studio Code", target="code.exe", source="test"
        ),
    ]
    return finder


def test_short_query_does_not_launch_substring_sibling():
    finder = _finder()
    assert finder.find_app("ai") is None
    assert finder.find_app("excel") is None


def test_exact_short_name_and_real_substring_still_match():
    finder = _finder()
    assert finder.find_app("x")["name"] == "X"
    assert finder.find_app("code")["name"] == "Visual Studio Code"
