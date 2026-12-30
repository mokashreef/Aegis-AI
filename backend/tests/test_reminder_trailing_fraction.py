"""«ساعتين ونص» is 2.5 hours; the trailing half must not be dropped."""

from aegis_core.automation.reminder_manager import ReminderManager


def _sec_title(text):
    return ReminderManager.parse_relative_duration(text)


def test_dual_and_spelled_quantities_with_half():
    assert _sec_title("ذكرني بعد ساعتين ونص بالاجتماع")[0] == 9000
    assert _sec_title("ذكرني بعد ثلاث ساعات ونص")[0] == 12600
    assert _sec_title("ذكرني بعد دقيقتين ونص")[0] == 150
    assert _sec_title("ذكرني بعد 10 دقائق ونص")[0] == 630


def test_quarter_and_title_cleaned():
    sec, title = _sec_title("ذكرني بعد ساعتين وربع بالاجتماع")
    assert sec == 8100
    assert "ونص" not in title and "وربع" not in title


def test_existing_compounds_unchanged():
    assert _sec_title("ذكرني بعد ساعة ونص")[0] == 5400
    assert _sec_title("ذكرني بعد ساعة وربع")[0] == 4500
    assert _sec_title("ذكرني بعد نص ساعة")[0] == 1800
    assert _sec_title("ذكرني بعد دقيقة ونص")[0] == 90
    assert _sec_title("ذكرني بعد ساعتين")[0] == 7200
