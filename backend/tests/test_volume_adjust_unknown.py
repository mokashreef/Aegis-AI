"""adjust_volume must not set an absolute level when the current
level could not be read (get_status reports level 0 on failure, so
"raise by 10" used to set the volume to exactly 10%)."""
from aegis_core.automation.volume_manager import VolumeManager


def test_adjust_refuses_when_current_unknown(monkeypatch):
    monkeypatch.setattr(
        VolumeManager, "get_status",
        classmethod(lambda cls: {"success": False, "error": "no device", "level": 0}),
    )
    called = []
    monkeypatch.setattr(
        VolumeManager, "set_volume",
        classmethod(lambda cls, level: called.append(level) or {"success": True}),
    )
    result = VolumeManager.adjust_volume(10)
    assert result["success"] is False
    assert called == []


def test_adjust_still_relative_when_current_known(monkeypatch):
    monkeypatch.setattr(
        VolumeManager, "get_status",
        classmethod(lambda cls: {"success": True, "level": 40}),
    )
    seen = {}
    def fake_set(cls, level):
        seen["level"] = level
        return {"success": True, "level": level}
    monkeypatch.setattr(VolumeManager, "set_volume", classmethod(fake_set))
    assert VolumeManager.adjust_volume(10)["level"] == 50
    assert VolumeManager.adjust_volume(-15)["level"] == 25
