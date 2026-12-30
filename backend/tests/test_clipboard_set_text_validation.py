"""set_text must reject non-strings before emptying the clipboard."""

from aegis_core.automation import clipboard_manager
from aegis_core.automation.clipboard_manager import ClipboardManager


def test_non_string_rejected_before_platform_access(monkeypatch):
    # Pretend to be Windows: validation must return False before any
    # Win32 access (ctypes.windll does not exist off Windows, and on
    # Windows EmptyClipboard must never run for invalid input).
    monkeypatch.setattr(clipboard_manager.os, "name", "nt")
    assert ClipboardManager.set_text(None) is False
    assert ClipboardManager.set_text(123) is False
    assert ClipboardManager.set_text({"text": "x"}) is False
