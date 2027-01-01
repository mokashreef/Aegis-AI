"""capture(target=...) must honour "window" and reject unknown targets.

Regression: target was accepted but never used, so target="window"
captured the whole desktop (including other windows) and an unknown
target silently captured everything instead of being rejected.
"""

import importlib

from PIL import Image, ImageGrab

# The package exports a ready ScreenCaptureEngine instance named
# screen_capture, shadowing the submodule attribute; import the
# module itself so monkeypatching its helpers takes effect.
sc = importlib.import_module("aegis_core.automation.screen_capture")
from aegis_core.automation.screen_capture import ScreenCaptureEngine
from aegis_core.config import settings


def test_window_target_grabs_only_foreground_bbox(monkeypatch, tmp_path):
    calls = []

    def fake_grab(**kwargs):
        calls.append(kwargs)
        return Image.new("RGB", (800, 600), "white")

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(sc, "_ensure_interactive_desktop", lambda: True)
    monkeypatch.setattr(
        sc, "_foreground_window_bbox", lambda: (100, 50, 900, 650)
    )
    monkeypatch.setattr(ImageGrab, "grab", fake_grab)

    result = ScreenCaptureEngine.capture(target="window")

    assert result["success"] is True
    assert calls == [{"bbox": (100, 50, 900, 650), "all_screens": True}]
    assert result["width"] == 800
    assert result["height"] == 600


def test_unknown_target_does_not_capture(monkeypatch, tmp_path):
    def forbidden_grab(**kwargs):
        raise AssertionError("must not grab for an unknown target")

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(ImageGrab, "grab", forbidden_grab)

    result = ScreenCaptureEngine.capture(target="banana")

    assert result["success"] is False
    assert result["error"] == "invalid_capture_target"


def test_window_target_without_foreground_window_fails_honestly(
    monkeypatch, tmp_path
):
    def forbidden_grab(**kwargs):
        raise AssertionError("must not grab the desktop as a fallback")

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(sc, "_foreground_window_bbox", lambda: None)
    monkeypatch.setattr(ImageGrab, "grab", forbidden_grab)

    result = ScreenCaptureEngine.capture(target="window")

    assert result["success"] is False
    assert result["error"] == "no_foreground_window"
