"""«بكرا/غداً الساعة 9» must land tomorrow, not today-when-still-ahead."""

from datetime import datetime, timedelta

from aegis_core.automation.reminder_manager import ReminderManager


def _parse(text):
    dt, title = ReminderManager.parse_absolute_time(text)
    assert dt is not None, text
    return dt, title


def test_tomorrow_marker_pins_next_day():
    today = datetime.now().date()
    for text in (
        "ذكرني بكرا الساعة 9 صباحاً بالاجتماع",
        "ذكرني بكرة الساعة 9 صباحاً بالاجتماع",
        "ذكرني غداً الساعة 9 صباحاً بالاجتماع",
        "remind me tomorrow at 9am about the meeting",
    ):
        dt, title = _parse(text)
        assert dt.date() == today + timedelta(days=1), text
        assert (dt.hour, dt.minute) == (9, 0), text
        assert "كرا" not in title and "غداً" not in title, text


def test_day_after_tomorrow_marker():
    dt, _ = _parse("ذكرني بعد بكرة الساعة 9 صباحاً بالاجتماع")
    assert dt.date() == datetime.now().date() + timedelta(days=2)
    assert dt.hour == 9


def test_no_marker_keeps_same_day_behaviour():
    dt, _ = _parse("ذكرني الساعة 9 صباحاً بالاجتماع")
    assert dt > datetime.now()
    assert dt.hour == 9
