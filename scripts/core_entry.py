"""PyInstaller entrypoint for the bundled ``aegis-core`` sidecar.

Kept outside the package so PyInstaller freezes a plain script; in a source
checkout it adds ``backend/`` to sys.path, in the frozen binary the package
is already bundled.
"""

import os
import sys
from pathlib import Path


def _ensure_std_streams() -> None:
    """Windowed (``--noconsole``) Windows builds start with
    ``sys.stdout``/``sys.stderr`` set to ``None``, which crashes logging
    setup in uvicorn/FastAPI. Point missing streams at a log file in the
    per-user storage dir (or devnull as a last resort)."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    storage = os.environ.get("AEGIS_STORAGE_DIR")
    if storage:
        try:
            log_dir = Path(storage) / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            stream = open(log_dir / "core.log", "a", encoding="utf-8", buffering=1)
        except OSError:
            stream = None
    if stream is None:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


_ensure_std_streams()

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

def _run() -> None:
    try:
        from aegis_core.__main__ import main

        main()
    except BaseException:
        # A windowed sidecar has no console: without this, a startup crash
        # is invisible. Always leave the traceback in the log stream.
        import traceback

        traceback.print_exc()
        if sys.stderr is not None:
            sys.stderr.flush()
        raise


if __name__ == "__main__":
    _run()
