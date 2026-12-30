"""A missing/corrupt OCR image returns the Arabic error dict, not a raise.

Regression: image acquisition in extract_text sat outside any try, so a
deleted screenshot path raised FileNotFoundError (and a corrupt file
UnidentifiedImageError) to the caller instead of the {success: False,
error: ...} result every other OCR failure returns.
"""

from aegis_core.automation.screen_ocr import ScreenOCREngine


async def test_missing_image_returns_error_dict(tmp_path, monkeypatch):
    engine = ScreenOCREngine()
    monkeypatch.setattr(engine, "get_available_languages", lambda: [])
    result = await engine.extract_text(str(tmp_path / "gone.png"))
    assert result["success"] is False
    assert result["lines"] == []
    assert "ما قدرت أفتح الصورة" in result["error"]


async def test_corrupt_image_returns_error_dict(tmp_path, monkeypatch):
    engine = ScreenOCREngine()
    monkeypatch.setattr(engine, "get_available_languages", lambda: [])
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"this is not an image")
    result = await engine.extract_text(str(bad))
    assert result["success"] is False
    assert "ما قدرت أفتح الصورة" in result["error"]
