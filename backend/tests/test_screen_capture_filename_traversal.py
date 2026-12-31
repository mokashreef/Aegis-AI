"""capture(save_filename=...) must never write outside the screenshots cache.

Regression: the caller-supplied name was joined onto the cache dir
verbatim, so save_filename="../../evil.png" (or an absolute path)
wrote the screenshot outside the cache, overwriting whatever file was
already there; a non-string name crashed on cache_dir / 123.
"""

from pathlib import Path

from PIL import Image, ImageGrab

from aegis_core.automation.screen_capture import ScreenCaptureEngine
from aegis_core.config import settings


def _capture(monkeypatch, tmp_path, save_filename):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(
        ImageGrab, "grab",
        lambda all_screens=True: Image.new("RGB", (4, 4), "white"),
    )
    return ScreenCaptureEngine.capture(save_filename=save_filename)


def test_traversal_name_stays_inside_cache(monkeypatch, tmp_path):
    result = _capture(monkeypatch, tmp_path, "../../evil.png")
    assert result["success"] is True
    written = Path(result["path"])
    assert written.name == "evil.png"
    assert written.parent == (tmp_path / "cache" / "screenshots").resolve()
    # ../../ from cache/screenshots would have landed in tmp_path itself.
    assert not (tmp_path / "evil.png").exists()


def test_absolute_and_windows_paths_stay_inside_cache(monkeypatch, tmp_path):
    outside = tmp_path / "abs.png"
    result = _capture(monkeypatch, tmp_path, str(outside))
    assert result["success"] is True
    assert Path(result["path"]).parent == (
        tmp_path / "cache" / "screenshots"
    ).resolve()
    assert not outside.exists()

    result = _capture(monkeypatch, tmp_path, "..\\..\\win.png")
    assert result["success"] is True
    assert Path(result["path"]).name == "win.png"
    assert not (tmp_path / "win.png").exists()


def test_plain_name_and_bad_names(monkeypatch, tmp_path):
    result = _capture(monkeypatch, tmp_path, "screen_analysis.jpg")
    assert result["success"] is True
    assert Path(result["path"]).name == "screen_analysis.jpg"

    for bad in ("..", ".", "", 123, None):
        result = _capture(monkeypatch, tmp_path, bad)
        assert result["success"] is True, bad
        assert Path(result["path"]).name == "capture.png", bad
