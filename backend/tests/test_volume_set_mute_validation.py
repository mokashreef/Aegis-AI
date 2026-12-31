"""set_mute must reject non-boolean arguments instead of guessing.

Regression: set_mute("false") is truthy, so it muted the system --
the opposite of what was asked -- while reporting success with
is_muted="false" (a string). set_volume/adjust_volume already reject
invalid levels; set_mute validated nothing.
"""

from aegis_core.automation.volume_manager import VolumeManager


class _FakeEndpoint:
    def __init__(self):
        self.set_mute_calls = []

    def SetMute(self, value, _context):
        self.set_mute_calls.append(value)


def _mock_endpoint(monkeypatch):
    endpoint = _FakeEndpoint()
    monkeypatch.setattr(
        VolumeManager, "_get_endpoint", classmethod(lambda cls: endpoint)
    )
    return endpoint


def test_non_bool_mute_rejected_without_touching_audio(monkeypatch):
    endpoint = _mock_endpoint(monkeypatch)
    for bad in ("false", "true", None, 1, 0, [], {}):
        result = VolumeManager.set_mute(bad)
        assert result["success"] is False, bad
        assert "error" in result
    assert endpoint.set_mute_calls == []


def test_bool_mute_still_works(monkeypatch):
    endpoint = _mock_endpoint(monkeypatch)
    result = VolumeManager.set_mute(True)
    assert result["success"] is True
    assert result["is_muted"] is True
    result = VolumeManager.set_mute(False)
    assert result["success"] is True
    assert result["is_muted"] is False
    assert endpoint.set_mute_calls == [1, 0]
