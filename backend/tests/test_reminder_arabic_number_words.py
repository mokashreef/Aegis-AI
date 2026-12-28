"""Spelled-out Arabic durations («ثلاث ساعات», «خمس دقائق») are how
people actually speak; they used to parse as zero duration, so the
reminder silently failed (issue #34: Aegis does not understand Arabic)."""
from aegis_core.automation.reminder_manager import ReminderManager


def test_arabic_number_word_hours():
    assert ReminderManager.parse_relative_duration("ذكرني بعد ثلاث ساعات")[0] == 3 * 3600
    assert ReminderManager.parse_relative_duration("ذكرني بعد أربع ساعات")[0] == 4 * 3600


def test_arabic_number_word_minutes():
    assert ReminderManager.parse_relative_duration("ذكرني بعد خمس دقائق")[0] == 5 * 60
    assert ReminderManager.parse_relative_duration("ذكرني بعد عشر دقائق")[0] == 10 * 60
    assert ReminderManager.parse_relative_duration("ذكرني بعد عشرين دقيقة")[0] == 20 * 60


def test_arabic_number_word_seconds_and_title():
    sec, title = ReminderManager.parse_relative_duration("ذكرني بعد ثلاثين ثانية بالاجتماع")
    assert sec == 30
    assert "ثلاثين" not in title


def test_digit_durations_unchanged():
    assert ReminderManager.parse_relative_duration("ذكرني بعد 10 دقائق")[0] == 600
    assert ReminderManager.parse_relative_duration("ذكرني بعد نص ساعة")[0] == 1800
