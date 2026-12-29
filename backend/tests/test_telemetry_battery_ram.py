"""Battery and RAM percent must reach the telemetry consumer."""

from types import SimpleNamespace

from aegis_core.utils import system_info


def test_battery_and_ram_keys(monkeypatch):
    monkeypatch.setattr(system_info.psutil, "sensors_battery",
                        lambda: SimpleNamespace(percent=73, power_plugged=True))
    monkeypatch.setattr(
        system_info.psutil, "virtual_memory",
        lambda: SimpleNamespace(total=16 * 1024**3, available=8 * 1024**3,
                                used=8 * 1024**3, percent=41.0))
    telemetry = system_info.get_system_telemetry()
    assert telemetry["battery"]["percent"] == 73
    assert telemetry["battery"]["power_plugged"] is True
    assert telemetry["memory"]["usage_percent"] == 41.0
    assert telemetry["memory"]["percent_used"] == 41.0


def test_no_battery_is_none_not_crash(monkeypatch):
    monkeypatch.setattr(system_info.psutil, "sensors_battery", lambda: None)
    assert system_info.get_system_telemetry()["battery"] is None
