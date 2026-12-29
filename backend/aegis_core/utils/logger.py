"""
Aegis AI - Structured Logging Utility.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


def setup_logger(
    name: str = "aegis",
    log_dir: Optional[Path] = None,
    debug: bool = False,
) -> logging.Logger:
    """Configures and returns a thread-safe, structured logger."""
    log_instance = logging.getLogger(name)
    if log_instance.handlers:
        # Already configured (the app logger is created at import
        # with console only): a later log_dir request must still add
        # the file handler instead of being silently ignored.
        log_instance.setLevel(logging.DEBUG if debug else logging.INFO)
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            file_path = log_dir / "aegis.log"
            already = any(
                isinstance(h, RotatingFileHandler)
                and Path(h.baseFilename) == file_path.resolve()
                for h in log_instance.handlers
            )
            if not already:
                fmt = logging.Formatter(
                    fmt="%(asctime)s [%(levelname)s] [%(name)s:%(lineno)d] - %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
                fh = RotatingFileHandler(
                    filename=str(file_path), maxBytes=10 * 1024 * 1024,
                    backupCount=5, encoding="utf-8")
                fh.setLevel(logging.DEBUG)
                fh.setFormatter(fmt)
                log_instance.addHandler(fh)
        return log_instance

    log_instance.setLevel(logging.DEBUG if debug else logging.INFO)

    log_format = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] [%(name)s:%(lineno)d] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console Stream Handler. On Windows the console/file encoding is
    # often cp1252, which raised UnicodeEncodeError (a full traceback in
    # the log) the first time an Arabic note was logged in the v2.3.0
    # Windows user test. Force UTF-8 with a safe fallback so logging a
    # user's Arabic text can never crash the handler.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except Exception:
            pass
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG if debug else logging.INFO)
    console_handler.setFormatter(log_format)
    log_instance.addHandler(console_handler)

    # Rotating File Handler
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_path = log_dir / "aegis.log"
        file_handler = RotatingFileHandler(
            filename=str(file_path),
            maxBytes=10 * 1024 * 1024,  # 10 MB per file
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(log_format)
        log_instance.addHandler(file_handler)

    return log_instance


# Default application logger instance
logger = setup_logger(name="aegis")
