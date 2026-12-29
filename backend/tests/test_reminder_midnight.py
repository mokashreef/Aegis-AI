"""12 بالليل = midnight; neighbouring day-parts keep their meaning."""

from aegis_core.automation.reminder_manager import ReminderManager


def _hour(text):
    dt, _ = ReminderManager.parse_absolute_time(text)
    assert dt is not None, text
    return dt.hour


def test_midnight_billayl():
    assert _hour("ذكرني الساعة 12 بالليل بالدواء") == 0
    assert _hour("12:00 بالليل") == 0


def test_neighbouring_day_parts_unchanged():
    assert _hour("ذكرني الساعة 12 ظهراً بالاجتماع") == 12
    assert _hour("ذكرني الساعة 12 صباحاً بالدواء") == 0
    assert _hour("ذكرني الساعة 11 بالليل بالدواء") == 23
