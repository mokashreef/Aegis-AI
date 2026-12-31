"""«المغرب / العشاء / فجراً» are real day-parts, not title text.

Regression: parse_absolute_time only knew صباحاً/مساءً/عصراً/ظهراً/بالليل,
so «بكرا الساعة 7 المغرب» scheduled 07:00 instead of 19:00 and left
«المغرب» in the title; «5 فجراً» leaked into the title (and the
same-day guess could turn it into 17:00).
"""

from aegis_core.automation.reminder_manager import ReminderManager


def _parse(text):
    dt, title = ReminderManager.parse_absolute_time(text)
    assert dt is not None, text
    return dt, title


def test_maghrib_is_evening_not_morning():
    dt, title = _parse("ذكرني بكرا الساعة 7 المغرب بالدواء")
    assert dt.hour == 19
    assert title == "الدواء"


def test_isha_is_evening():
    dt, _ = _parse("ذكرني بكرا الساعة 8 العشاء بالاجتماع")
    assert dt.hour == 20


def test_fajr_is_morning_and_not_in_title():
    dt, title = _parse("ذكرني بكرا الساعة 5 فجراً بالدواء")
    assert dt.hour == 5
    assert title == "الدواء"


def test_twelve_fajr_is_midnight():
    dt, _ = _parse("ذكرني بكرا الساعة 12 فجراً بالدواء")
    assert dt.hour == 0


def test_bare_time_with_maghrib():
    dt, _ = _parse("بكرا 7:30 المغرب")
    assert (dt.hour, dt.minute) == (19, 30)


def test_existing_day_parts_unchanged():
    assert _parse("ذكرني بكرا الساعة 4 عصراً بالدواء")[0].hour == 16
    assert _parse("ذكرني بكرا الساعة 12 ظهراً بالاجتماع")[0].hour == 12
