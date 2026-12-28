"""History import: it runs in a separate process (scripts/backfill.py), started and stopped by the server.

Next to the database there are `backfill.lock`, held by whoever is importing (one import at a time, it is released
by itself when the process ends), and `backfill.json`, with progress and outcome.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import date
from typing import IO

from .config import PROJECT_DIR, Settings

log = logging.getLogger("app")

_guard = threading.Lock()                   # start and stop come from requests in different threads
_child: subprocess.Popen | None = None      # the import started by this server
_stopping = False

# step: 0 starting, 1 ticket list, 2 replies · outcome: done, stopped, error (None = running)
# result: checked, tickets, replies, verified (day) · the page has the same fields in frontend/src/api/types.ts
EMPTY = {"from": None, "step": 0, "done": None, "total": None, "day": None, "seconds_left": None,
         "outcome": None, "result": None, "error": None}


def take_lock(settings: Settings, patience: float = 1.0) -> IO | None:
    """The lock, to be kept open for the whole import; None if another import is running.
    It insists for a moment: the server takes it too, for an instant, when it checks whether there is an import."""
    lock = open(settings.db_path.with_name("backfill.lock"), "w")
    deadline = time.monotonic() + patience
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock
        except BlockingIOError:
            if time.monotonic() >= deadline:
                lock.close()
                return None
            time.sleep(0.05)


def locked(settings: Settings) -> bool:
    """Whether someone is importing: this server, another one or a terminal."""
    with open(settings.db_path.with_name("backfill.lock"), "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def write_state(settings: Settings, start: date, step: int = 0, outcome: str | None = None, **progress) -> None:
    path = settings.db_path.with_name("backfill.json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**EMPTY, "from": start.isoformat(), "step": step, "outcome": outcome, **progress}), encoding="utf-8")
    os.replace(tmp, path)  # whoever reads never finds a half-written file


def _own() -> bool:
    return _child is not None and _child.poll() is None


def state(settings: Settings) -> dict | None:
    """The import running or the last one done; None if there has never been one."""
    own = _own()
    running = own or locked(settings)
    try:
        saved = json.loads(settings.db_path.with_name("backfill.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        if not running:
            return None
        saved = dict(EMPTY)
    if not running and saved["outcome"] is None:    # process killed or computer turned off
        saved["outcome"] = "stopped"
    # `own`: only the import started by this server can be stopped from here
    return {**saved, "running": running, "own": own, "stopping": own and _stopping}


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def added(tickets: int, replies: int) -> str:
    return f"{_count(tickets, 'new ticket', 'new tickets')}, {_count(replies, 'new reply', 'new replies')}"


def duration(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s" if m else f"{s}s"


def describe(state: dict) -> str:
    """Progress or outcome for the terminal and the log; the page writes its own, in the user's language."""
    s = {**EMPTY, **state}
    done, total, r = s["done"], s["total"], s["result"]
    if s["error"]:
        return s["error"]
    if r and r["checked"] is not None:
        # with nothing new, "0 new tickets" would look like a failed import: it says they were already here
        new = f": {added(r['tickets'], r['replies'])}" if r["tickets"] or r["replies"] else ", all already here"
        return f"{_count(r['checked'], 'ticket', 'tickets')} checked{new}. Data verified since {date.fromisoformat(r['verified']):%d/%m/%Y}"
    if r:
        return added(r["tickets"], r["replies"])
    if done is None:
        return ""
    day = f" · {date.fromisoformat(s['day']):%d/%m/%y}" if s["day"] else ""
    if s["step"] == 1:
        return _count(done, "ticket", "tickets") + (", complete" if total is not None else day)
    if done == 0:
        return f"{_count(total, 'ticket', 'tickets')} to read" if total else "nothing to read"
    left = f" · {duration(s['seconds_left'])} left" if s["seconds_left"] is not None else ""
    percent = int(min(1.0, done / total) * 100) if total else 100
    return f"{done:>{len(str(total))}}/{total} {percent:>3}%{day}{left}"


def start(settings: Settings, day: date) -> bool:
    """False if an import is already running."""
    global _child, _stopping
    with _guard:
        if _own() or locked(settings):
            return False
        write_state(settings, day)
        # its own session: the Ctrl+C given to the server must not reach it, stop() sends the signal
        _child = subprocess.Popen([sys.executable, "-m", "scripts.backfill", "--from", day.isoformat()],
                                  cwd=PROJECT_DIR / "backend", stdin=subprocess.DEVNULL, start_new_session=True)
        _stopping = False
    log.info("History import from %s started", f"{day:%d/%m/%Y}")
    return True


def stop(wait: float = 0) -> bool:
    """Asks the import to save and exit. False if there is none started by this server."""
    global _stopping
    with _guard:
        if _child is None or not _own():
            return False
        if not _stopping:       # a second signal would make it exit without saving
            _stopping = True
            _child.terminate()
    if wait:
        try:
            _child.wait(wait)
        except subprocess.TimeoutExpired:
            log.warning("The import is still saving: it will finish by itself")
    return True
