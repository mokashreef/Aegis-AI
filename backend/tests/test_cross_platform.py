"""Phase 1 cross-platform foundation tests (Windows / macOS / Linux)."""

import sys
from pathlib import Path

from aegis_core.config import _default_storage_dir, settings
from aegis_core.desktop.window import DesktopOverlayManager, get_active_monitor_bounds

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_storage_dir_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("AEGIS_STORAGE_DIR", str(tmp_path / "aegis-data"))
    assert _default_storage_dir() == tmp_path / "aegis-data"


def test_cors_includes_tauri_origins():
    # macOS/Linux webview origin and Windows WebView2 origin.
    assert "tauri://localhost" in settings.cors_origins
    assert "http://tauri.localhost" in settings.cors_origins


def test_overlay_manager_imports_and_defaults_everywhere():
    manager = DesktopOverlayManager()
    assert manager.is_visible is False
    bounds = get_active_monitor_bounds(width=760, height=620)
    assert bounds["width"] > 0 and bounds["height"] > 0
    if sys.platform != "win32":
        assert bounds == {"x": 0, "y": 0, "width": 760, "height": 620}


def test_windows_only_dependencies_are_marker_gated():
    requirements = (REPO_ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
    for package in ("pywebview", "pystray", "pycaw", "comtypes", "winocr"):
        lines = [line for line in requirements.splitlines() if line.startswith(package)]
        assert lines, f"{package} missing from requirements.txt"
        assert all('sys_platform == "win32"' in line for line in lines), package
    # v2.0.0: STT + wake-word stack ships in the bundle (push-to-talk out
    # of the box); Piper offline TTS stays an optional extra.
    for package in ("faster-whisper", "onnxruntime", "sounddevice", "edge-tts"):
        assert any(
            line.startswith(package) for line in requirements.splitlines()
        ), package
    assert not any(
        line.startswith("piper-tts") for line in requirements.splitlines()
    )


def test_core_entrypoint_module_exists():
    import aegis_core.__main__ as entry

    assert callable(entry.main)
