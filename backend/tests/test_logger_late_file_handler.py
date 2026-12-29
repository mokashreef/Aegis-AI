"""setup_logger(log_dir=...) after first creation must add the file."""

import logging
from logging.handlers import RotatingFileHandler

from aegis_core.utils.logger import setup_logger


def test_late_log_dir_adds_file_handler(tmp_path):
    name = "aegis-test-late-file"
    logger = setup_logger(name=name)
    try:
        logger = setup_logger(name=name, log_dir=tmp_path)
        logger.info("late file handler probe")
        for h in logger.handlers:
            h.flush()
        log_file = tmp_path / "aegis.log"
        assert log_file.exists()
        assert "late file handler probe" in log_file.read_text(encoding="utf-8")
        # Repeat call must not duplicate the file handler.
        logger = setup_logger(name=name, log_dir=tmp_path)
        file_handlers = [h for h in logger.handlers
                         if isinstance(h, RotatingFileHandler)]
        assert len(file_handlers) == 1
    finally:
        for h in list(logger.handlers):
            logger.removeHandler(h)
            h.close()
        logging.getLogger(name).handlers.clear()
