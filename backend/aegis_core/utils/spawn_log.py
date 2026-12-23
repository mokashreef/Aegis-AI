"""Log every child process the core launches, so a stray console window
on Windows can be traced from core.log instead of guessed at."""
import os
import subprocess
from typing import Any, List

from aegis_core.utils.logger import logger

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def log_spawn(kind: str, command: Any) -> None:
    logger.info("spawn[%s] %r", kind, command)


def popen_no_window(command: List[str], kind: str = "popen", **kw: Any) -> subprocess.Popen:
    log_spawn(kind, command)
    kw.setdefault("stdin", subprocess.DEVNULL)
    kw.setdefault("stdout", subprocess.DEVNULL)
    kw.setdefault("stderr", subprocess.DEVNULL)
    if os.name == "nt":
        kw["creationflags"] = kw.get("creationflags", 0) | NO_WINDOW
    return subprocess.Popen(command, **kw)
