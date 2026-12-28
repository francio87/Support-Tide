"""Logs to the console and to a rotating file, data/support-tide.log."""
from __future__ import annotations

import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler

from uvicorn.logging import DefaultFormatter

from .config import Settings

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _failed_request(record: logging.LogRecord) -> bool:
    """uvicorn access line, args = (client, method, path, HTTP version, status): errors only."""
    return record.args[4] >= 400  # pyright: ignore[reportOperatorIssue, reportArgumentType, reportOptionalSubscript]


def apply_logging(settings: Settings) -> None:
    """Level and time zone: at startup and when they change from the Settings page."""
    os.environ["TZ"] = settings.timezone  # log times in the configured time zone (a container is in UTC)
    time.tzset()
    debug = settings.log_level == "DEBUG"
    logging.getLogger().setLevel(settings.log_level)
    # httpx logs every request at INFO level: shown only with LOG_LEVEL=DEBUG
    logging.getLogger("httpx").setLevel(logging.DEBUG if debug else logging.WARNING)
    # the page queries the server all the time: successful requests are shown only with LOG_LEVEL=DEBUG
    access = logging.getLogger("uvicorn.access")
    (access.removeFilter if debug else access.addFilter)(_failed_request)


def setup_logging(settings: Settings) -> None:
    root = logging.getLogger()
    if getattr(root, "_support_tide", False):
        return
    console = logging.StreamHandler()
    # same look as the uvicorn lines: colored level if the console is a terminal
    console.setFormatter(DefaultFormatter("%(levelprefix)s %(asctime)s %(message)s", datefmt="%H:%M:%S",
                                          use_colors=sys.stderr.isatty()))
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(settings.db_path.parent / "support-tide.log",
                               maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(logging.Formatter(FORMAT))
    root.addHandler(console)
    root.addHandler(file)
    apply_logging(settings)
    setattr(root, "_support_tide", True)
