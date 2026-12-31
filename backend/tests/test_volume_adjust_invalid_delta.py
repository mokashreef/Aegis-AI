"""adjust_volume must reject a non-numeric delta like set_volume does.

Regression: adjust_volume("10") / adjust_volume(None) raised TypeError
on current + delta (an LLM tool call with a mistyped/null argument),
and adjust_volume(True) silently raised the volume by 1%.
"""

from aegis_core.automation.volume_manager import VolumeManager


def _mock_current(monkeypatch, called):
    monkeypatch.setattr(
        VolumeManager, "get_status",
        classmethod(lambda cls: {"success": True, "level": 40, "is_muted": False}),
    )
    monkeypatch.setattr(
        VolumeManager, "set_volume",
        classmethod(
            lambda cls, level: called.append(level)
            or {"success": True, "level": level}
        ),
    )


def test_invalid_delta_rejected_without_touching_volume(monkeypatch):
    called = []
    _mock_current(monkeypatch, called)
    for bad in ("10", None, True, False, float("nan"), float("inf"), {}):
        result = VolumeManager.adjust_volume(bad)
        assert result["success"] is False, bad
        assert "error" in result
    assert called == []


def test_valid_delta_still_adjusts_relatively(monkeypatch):
    called = []
    _mock_current(monkeypatch, called)
    assert VolumeManager.adjust_volume(10)["level"] == 50
    assert VolumeManager.adjust_volume(-15)["level"] == 25
    assert called == [50, 25]
