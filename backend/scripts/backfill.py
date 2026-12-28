"""Imports the ticket history from Freshdesk into the local database (reads only).

The server starts it (app/backfill_job.py), from the page or with ./run.sh --backfill 2026-12-01.
By hand, from backend/: python -m scripts.backfill --from 2026-12-01
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timezone
from functools import partial
from typing import Callable

from app import backfill_job, db
from app.config import load_settings
from app.freshdesk import StopRequested, limiter
from app.logging_setup import setup_logging
from app.sync import ARCHIVE_DAYS, first_complete_day, run_sync

log = logging.getLogger("backfill")
log.setLevel(logging.INFO)  # the progress shows even with LOG_LEVEL=WARNING
GREEN, YELLOW, RED = 32, 33, 31


class ProgressPrinter:
    """Shows how far the backfill has got, with an estimate of the time left: one log line at most every `every` seconds.
    `report(step, **progress)` receives the same progress, at most once a second."""

    def __init__(self, every: float = 30.0, report: Callable[..., None] | None = None):
        self.every = every
        self.report = report
        self._last = self._reported = float("-inf")  # the first line always goes out: monotonic() can start from 0
        self._phase_start: dict[str, float] = {}

    def __call__(self, phase: str, done: int, total: int | None, updated_at: str | None = None) -> None:
        now = time.monotonic()
        elapsed = now - self._phase_start.setdefault(phase, now)
        reading = phase == "conversations"
        progress = {
            "done": done, "total": total,
            # day (in the configured time zone) of the ticket's last update: that is the order they come in
            "day": db.parse_utc(updated_at).astimezone().date().isoformat() if updated_at else None,
            # when slowed down, the pace so far would promise too much
            "seconds_left": int((total - done) * max(elapsed / done, limiter.slow_interval or 0)) if reading and total and 0 < done < total and elapsed > 0 else None,
        }
        finished = total is not None and done >= total or reading and done == 0
        step = 2 if reading else 1
        if self.report and (finished or now - self._reported >= 1):
            self._reported = now
            self.report(step, **progress)
        if finished or now - self._last >= self.every:
            self._last = now
            log.info("%s %s%s", "Replies" if reading else "List   ", backfill_job.describe({"step": step, **progress}),
                     quota_text(limiter.snapshot()))


def quota_text(q: dict) -> str:
    """E.g. " · quota 1650/3000"."""
    if not q.get("total") or q.get("remaining") is None:
        return ""
    slow = f" · slowed down: 1 every {q['slow_interval']:.0f}s" if q.get("slow_interval") else ""
    return f" · quota {q['remaining']}/{q['total']}{slow}"


def result(c: Counter[str], checked: int | None = None, verified: str | None = None) -> dict:
    return {"checked": checked, "tickets": c["tickets_added"], "replies": c["replies_added"], "verified": verified}


def log_changes(c: Counter[str]) -> None:
    for symbol, color, text in (
        ("[+]", GREEN, backfill_job.added(c["tickets_added"], c["replies_added"])),
        ("[*]", YELLOW, f"{c['tickets_updated']} tickets updated"),
        ("[-]", RED, f"{c['replies_removed']} replies removed (no longer on Freshdesk)"),
    ):
        log.info("  %s %s", symbol, text, extra={"color_message": f"  \033[{color}m%s\033[0m %s"})


def stop_on_signals() -> None:
    """Ctrl+C or SIGTERM: finishes the current request, saves and exits. A second signal exits at once."""
    def handler(signum, frame) -> None:
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        level = "\033[33mWARNING\033[0m" if sys.stderr.isatty() else "WARNING"
        # os.write and not the log: the signal can arrive while the log is writing
        os.write(2, f"\n{level}:  {datetime.now():%H:%M:%S} Stop requested: finishing the current read "
                    "and saving (Ctrl+C again to exit at once)\n".encode())
        limiter.request_stop()

    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)


def main() -> int:
    p = argparse.ArgumentParser(description="Imports from Freshdesk the tickets updated since a given date.")
    p.add_argument("--from", dest="from_", required=True, type=date.fromisoformat, metavar="YYYY-MM-DD",
                   help="Start date (local time)")
    start = p.parse_args().from_

    settings = load_settings()
    setup_logging(settings)
    if not settings.configured:
        log.error("Freshdesk not configured: enter domain and API key in the Settings of the page, or in .env")
        return 1
    lock = backfill_job.take_lock(settings)
    if lock is None:
        log.error("An import is already running: follow it and stop it from the page, or with Ctrl+C if it was started in a terminal")
        return 1
    with lock:
        return _import(settings, start)


def _import(settings, start: date) -> int:
    since = datetime(start.year, start.month, start.day, tzinfo=settings.tz).astimezone(timezone.utc)
    changes: Counter[str] = Counter()
    outcome: dict
    began = time.monotonic()
    stop_on_signals()
    backfill_job.write_state(settings, start)
    log.info("Importing the tickets updated since %s and their replies (if stopped, it saves and can be resumed)",
             f"{start:%d/%m/%Y}")
    available = first_complete_day(settings)
    if start < available:
        log.warning("Freshdesk does not list archived tickets (closed and untouched for %d days): before %s many "
                    "will be missing and the dashboard will mark those days as not verified", ARCHIVE_DAYS, f"{available:%d/%m/%Y}")
    try:
        progress = ProgressPrinter(report=partial(backfill_job.write_state, settings, start))
        checked = run_sync(settings, since=since, force_agents=True, all_conversations=True,
                           progress=progress, wait_for_quota=True, changes=changes)
        with closing(db.connect(settings.db_path)) as conn:
            verified = db.complete_since(conn)
        log.info("Import completed in %s", backfill_job.duration(time.monotonic() - began))
        code, outcome = 0, {"outcome": "done", "result": result(changes, checked, verified)}
    except (StopRequested, KeyboardInterrupt):
        log.info("Import stopped: what was downloaded is saved")
        code, outcome = 130, {"outcome": "stopped", "result": result(changes)}
    except Exception as e:
        log.error("Import stopped by an error: %s: %s", type(e).__name__, e)
        log.debug("Details", exc_info=True)
        code, outcome = 1, {"outcome": "error", "error": f"{type(e).__name__}: {e}"}
    backfill_job.write_state(settings, start, **outcome)
    log_changes(changes)
    if code:
        log.info("To resume: from the page, or with ./run.sh --backfill %s", start)
    return code


if __name__ == "__main__":
    sys.exit(main())
