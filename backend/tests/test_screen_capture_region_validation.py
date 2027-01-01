"""Unknown region / region+window must not silently capture everything.

Regression: crop_region returned the full frame for an unknown
region while the reply claimed the region was captured, and
region+target="window" cropped the window by full-frame fractions.
"""

import importlib

import pytest
from PIL import ImageGrab

sc = importlib.import_module("aegis_core.automation.screen_capture")
from aegis_core.automation.screen_capture import ScreenCaptureEngine
from aegis_core.config import settings


def _forbid_grab(monkeypatch, tmp_path):
    def forbidden_grab(**kwargs):
        raise AssertionError("must not grab for an invalid region")

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(ImageGrab, "grab", forbidden_grab)


@pytest.mark.parametrize("region", ["banana", 123])
def test_unknown_region_does_not_capture(monkeypatch, tmp_path, region):
    _forbid_grab(monkeypatch, tmp_path)
    result = ScreenCaptureEngine.capture(target="full", region=region)
    assert result["success"] is False
    assert result["error"] == "invalid_capture_region"


def test_region_with_window_target_is_rejected(monkeypatch, tmp_path):
    _forbid_grab(monkeypatch, tmp_path)
    monkeypatch.setattr(
        sc, "_foreground_window_bbox", lambda: (100, 50, 900, 650)
    )
    result = ScreenCaptureEngine.capture(target="window", region="top")
    assert result["success"] is False
    assert result["error"] == "capture_region_window_conflict"
