"""Decimal durations («2.5 hours», «1.5 ساعة») parse to the right seconds.

The integer number+unit regexes matched the tail of a decimal, so
«2.5 hours» became 5 hours and «1.5 minutes» became 5 minutes, while
«1.5 ساعة» hit the bare-ساعة word rule and became 1 hour.
"""

from aegis_core.automation.reminder_manager import ReminderManager


def test_decimal_hours_english():
    sec, _ = ReminderManager.parse_relative_duration("timer 2.5 hours")
    assert sec == 9000
    sec, _ = ReminderManager.parse_relative_duration("timer 1.5 hours")
    assert sec == 5400


def test_decimal_minutes_and_seconds():
    sec, _ = ReminderManager.parse_relative_duration("timer 1.5 minutes")
    assert sec == 90
    sec, _ = ReminderManager.parse_relative_duration("timer 0.5 minutes")
    assert sec == 30


def test_decimal_hours_arabic():
    sec, title = ReminderManager.parse_relative_duration("ذكرني بعد 1.5 ساعة")
    assert sec == 5400
    assert "1.5" not in title
    sec, _ = ReminderManager.parse_relative_duration("مؤقت 2.5 دقيقة")
    assert sec == 150


def test_integer_durations_unchanged():
    assert ReminderManager.parse_relative_duration("مؤقت 10 دقائق")[0] == 600
    assert ReminderManager.parse_relative_duration("timer for 2 hours")[0] == 7200
    assert ReminderManager.parse_relative_duration("ذكرني بعد نص ساعة")[0] == 1800
