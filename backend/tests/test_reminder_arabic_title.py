"""Arabic reminder titles must not keep a mangled «عد».

The title-prefix regex allowed a bare ب, which matched the first
letter of بعد, so «ذكرني بعد 10 دقائق بالاجتماع» produced the
title «عد بالاجتماع»."""
from aegis_core.automation.reminder_manager import ReminderManager


def test_relative_title_after_baad():
    sec, title = ReminderManager.parse_relative_duration("ذكرني بعد 10 دقائق بالاجتماع")
    assert sec == 600
    assert "عد" not in title.split()
    assert "بالاجتماع" in title


def test_relative_title_bare_baad():
    sec, title = ReminderManager.parse_relative_duration("ذكرني بعد نص ساعة")
    assert sec == 1800
    assert title == ""


def test_attached_ba_still_stripped():
    # «ذكرني بمكالمة ...» keeps working: the ب there is a real prefix.
    sec, title = ReminderManager.parse_relative_duration("ذكرني بعد 5 دقائق بمكالمة العمل")
    assert sec == 300
    assert "عد" not in title.split()
