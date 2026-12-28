"""Router-level fractional-hour reminders («ربع ساعة» / «نص ساعة»).

The intent router rewrites Arabic word-numbers before parsing; a bare
«ربع» -> 15 rewrite turned «ربع ساعة» into «15 ساعة», which the
duration parser read as a full hour. The direct parser always handled
these phrases — only the router path was wrong.
"""

from aegis_core.automation.intent_router import IntentRouter


def _duration(text):
    routed = IntentRouter.classify_and_route(text)
    assert routed is not None, text
    return routed["arguments"]["duration_seconds"]


def test_quarter_hour_reminder_is_15_minutes():
    assert _duration("ذكرني بعد ربع ساعة بالاجتماع") == 900


def test_half_hour_reminder_is_30_minutes():
    assert _duration("ذكرني بعد نص ساعة بالاجتماع") == 1800
    assert _duration("نبهني بعد نصف ساعة") == 1800


def test_word_number_minutes_still_parse():
    assert _duration("ذكرني بعد خمس دقائق") == 300
    assert _duration("ذكرني بعد عشر دقائق") == 600
