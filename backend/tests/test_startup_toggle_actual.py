"""toggle() must report what actually happened, not what was asked."""

from aegis_core.desktop.startup import WindowsStartupManager as Mgr


def _patch(monkeypatch, enabled, enable_result, disable_result):
    monkeypatch.setattr(Mgr, "is_enabled", classmethod(lambda cls: enabled))
    monkeypatch.setattr(Mgr, "enable", classmethod(lambda cls: enable_result))
    monkeypatch.setattr(Mgr, "disable", classmethod(lambda cls: disable_result))


def test_failed_enable_reports_off(monkeypatch):
    _patch(monkeypatch, enabled=False, enable_result=False, disable_result=True)
    assert Mgr.toggle() is False


def test_successful_enable_reports_on(monkeypatch):
    _patch(monkeypatch, enabled=False, enable_result=True, disable_result=True)
    assert Mgr.toggle() is True


def test_failed_disable_reports_still_on(monkeypatch):
    _patch(monkeypatch, enabled=True, enable_result=True, disable_result=False)
    assert Mgr.toggle() is True


def test_successful_disable_reports_off(monkeypatch):
    _patch(monkeypatch, enabled=True, enable_result=True, disable_result=True)
    assert Mgr.toggle() is False
