"""PyInstaller entrypoint for the bundled ``aegis-core`` sidecar.

Kept outside the package so PyInstaller freezes a plain script; in a source
checkout it adds ``backend/`` to sys.path, in the frozen binary the package
is already bundled.
"""

import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from aegis_core.__main__ import main

if __name__ == "__main__":
    main()
