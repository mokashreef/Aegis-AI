"""Aegis AI core entrypoint: ``python -m aegis_core``.

This is what the Tauri shell supervises in development and what PyInstaller
freezes into the ``aegis-core`` sidecar for release bundles. It only runs the
local FastAPI daemon; the desktop window/tray/hotkey belong to the shell.
"""

import uvicorn

from aegis_core.config import settings


def main() -> None:
    uvicorn.run(
        "aegis_core.main:app",
        host=settings.host,
        port=settings.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
