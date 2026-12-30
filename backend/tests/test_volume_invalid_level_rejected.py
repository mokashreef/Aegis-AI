"""set_volume must reject NaN/bool/string instead of acting on them.

Regression: clamped = max(0, min(100, level)) sat outside the try, so
set_volume("50") raised TypeError, set_volume(True) set 1% and
reported level=True, and set_volume(float("nan")) clamped to 100 --
an invalid level blasted the volume to maximum.
"""

from unittest.mock import patch

from aegis_core.automation.volume_manager import VolumeManager


class FakeEndpoint:
    def __init__(self):
        self.scalars = []

    def SetMasterVolumeLevelScalar(self, scalar, _ctx):
        self.scalars.append(scalar)

    def GetMute(self):
        return 0

    def SetMute(self, *_args):
        pass


def test_invalid_levels_rejected_without_touching_endpoint():
    endpoint = FakeEndpoint()
    with patch.object(VolumeManager, "_get_endpoint", return_value=endpoint):
        for bad in (float("nan"), float("inf"), "50", True, None):
            result = VolumeManager.set_volume(bad)
            assert result["success"] is False, bad
    assert endpoint.scalars == []


def test_float_level_rounds_to_int_percent():
    endpoint = FakeEndpoint()
    with patch.object(VolumeManager, "_get_endpoint", return_value=endpoint):
        result = VolumeManager.set_volume(50.6)
    assert result["success"] is True
    assert result["level"] == 51
    assert endpoint.scalars == [0.51]
