#!/usr/bin/env python3
"""Build the ``aegis-core`` Python sidecar for the Tauri bundle.

PyInstaller cannot cross-compile: run this on each target OS (the release
workflow does exactly that on Windows/macOS/Linux runners). The result is
placed where Tauri's ``externalBin`` expects it:

    apps/desktop-ui/src-tauri/binaries/aegis-core-<target-triple>[.exe]

Usage:
    pip install -r backend/requirements.txt pyinstaller
    python scripts/build_sidecar.py --target x86_64-unknown-linux-gnu

v2.0.0: the voice stack (faster-whisper STT + onnxruntime wake word) is
bundled, so the sidecar grows by roughly 100MB+ versus the old light core.
Model weights are not bundled: whisper tiny (~75MB) and the English
openWakeWord models (a few MB) download once on first use. Piper stays
excluded (optional requirements-voice.txt extra); edge-tts is bundled.
Not yet verified on Mohammad's Windows machine.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BINARIES_DIR = REPO_ROOT / "apps" / "desktop-ui" / "src-tauri" / "binaries"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        required=True,
        help="Rust target triple, e.g. x86_64-pc-windows-msvc, "
        "aarch64-apple-darwin, x86_64-apple-darwin, x86_64-unknown-linux-gnu",
    )
    args = parser.parse_args()

    work_dir = REPO_ROOT / "build" / "sidecar"
    dist_dir = work_dir / "dist"
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        # Windows: GUI-subsystem binary, never allocate a console window
        # (a console sidecar flashed terminal tabs on every core start).
        *(["--noconsole"] if sys.platform == "win32" else []),
        "--name",
        "aegis-core",
        "--paths",
        str(REPO_ROOT / "backend"),
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir / "work"),
        "--specpath",
        str(work_dir),
        # Uvicorn/FastAPI resolve some modules dynamically.
        "--collect-submodules",
        "uvicorn",
        "--hidden-import",
        "aegis_core.main",
        # Voice stack ships in the bundle (v2.0.0): offline STT +
        # English-only wake word. These packages load native libraries /
        # data files dynamically, so collect them fully.
        "--collect-all",
        "faster_whisper",
        "--collect-all",
        "ctranslate2",
        "--collect-all",
        "onnxruntime",
        "--collect-all",
        "sounddevice",
        "--collect-all",
        "tokenizers",
        "--hidden-import",
        "faster_whisper",
        "--hidden-import",
        "ctranslate2",
        "--hidden-import",
        "onnxruntime",
        "--hidden-import",
        "sounddevice",
        "--hidden-import",
        "numpy",
        "--hidden-import",
        "av",
        "--hidden-import",
        "huggingface_hub",
        # Piper offline TTS remains an optional opt-in extra
        # (requirements-voice.txt), never baked into the sidecar.
        "--exclude-module",
        "piper",
        "--hidden-import",
        "edge_tts",
        str(REPO_ROOT / "scripts" / "core_entry.py"),
    ]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True)

    built = dist_dir / ("aegis-core.exe" if sys.platform == "win32" else "aegis-core")
    if not built.is_file():
        print(f"PyInstaller did not produce {built}", file=sys.stderr)
        return 1

    BINARIES_DIR.mkdir(parents=True, exist_ok=True)
    suffix = ".exe" if args.target.endswith("windows-msvc") else ""
    destination = BINARIES_DIR / f"aegis-core-{args.target}{suffix}"
    shutil.copy2(built, destination)
    print(f"sidecar -> {destination} ({destination.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
