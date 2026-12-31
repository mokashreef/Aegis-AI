"""Chain splitting must not cut a connector out of the middle of a word.

Regression: the split regex matched "then" inside "Authenticator"
(\s* can match empty), so "open Authenticator then take a screenshot"
became ["open Au", "ticator", ...] and the chain never routed.
"""

from aegis_core.automation.routines import split_chain


def test_then_inside_a_word_does_not_split():
    assert split_chain("open Authenticator then take a screenshot") == [
        "open Authenticator",
        "take a screenshot",
    ]
    assert split_chain("open Authenticator") == []


def test_real_connectors_still_split():
    assert split_chain("open chrome and then take a screenshot") == [
        "open chrome",
        "take a screenshot",
    ]
    assert split_chain("افتح كروم ثم صوّر الشاشة") == [
        "افتح كروم",
        "صوّر الشاشة",
    ]
    assert split_chain("افتح كروم، ثم صوّر الشاشة") == [
        "افتح كروم",
        "صوّر الشاشة",
    ]
