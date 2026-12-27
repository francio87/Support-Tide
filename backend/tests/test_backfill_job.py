"""History import started by the server: a real process, but with a fake script instead of Freshdesk."""
import dataclasses
import subprocess
import sys
import time
from datetime import date, datetime, timedelta

import httpx
import pytest

from app import auth, backfill_job, db, main
from scripts import follow_backfill
from .conftest import logged_in

DEL = {"x-requested-with": "support-tide"}
# like the real script: holds the lock, writes the state, at the first SIGTERM saves and exits, at the second dies at once
SCRIPT = """
import dataclasses, signal, sys, time
from datetime import date
from pathlib import Path
from app import backfill_job
from app.config import get_settings
s = dataclasses.replace(get_settings(), db_path=Path(sys.argv[1]))
day = date.fromisoformat(sys.argv[2])
stop = []
def on_term(*_):
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    stop.append(1)
signal.signal(signal.SIGTERM, on_term)
lock = backfill_job.take_lock(s)
if lock is None:
    sys.exit(1)
backfill_job.write_state(s, day, 2, done=1, total=4)
while not stop:
    time.sleep(0.02)
while not s.db_path.with_name("save").exists():    # stays "stopping" until the test releases it
    time.sleep(0.02)
backfill_job.write_state(s, day, outcome="stopped", result={"checked": None, "tickets": 1, "replies": 2, "verified": None})
"""


def _wait(condition):
    end = time.monotonic() + 15
    while not condition():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.02)


@pytest.fixture()
def settings(settings, monkeypatch):
    s = dataclasses.replace(settings, domain="x", api_key="k")
    monkeypatch.setattr(main, "settings", s)
    monkeypatch.setattr(backfill_job, "_child", None)
    monkeypatch.setattr(backfill_job, "_stopping", False)
    s.db_path.with_name("save").touch()
    popen = subprocess.Popen

    def start(cmd, **kw):
        assert cmd[1:3] == ["-m", "scripts.backfill"] and kw["start_new_session"]    # the Ctrl+C must not reach it
        return popen([sys.executable, "-c", SCRIPT, str(s.db_path), cmd[cmd.index("--from") + 1]], **kw)
    monkeypatch.setattr(backfill_job.subprocess, "Popen", start)
    yield s
    if backfill_job._child:
        backfill_job._child.kill()
        backfill_job._child.wait()


def _state(client):
    return client.get("/api/status").json()["backfill"]


def test_start_progress_and_clean_stop(client, settings):
    settings.db_path.with_name("save").unlink()
    assert _state(client) is None
    assert client.post("/api/backfill", json={"from": "2026-12-01"}).status_code == 202
    _wait(lambda: _state(client)["step"] == 2)
    b = _state(client)
    assert b["running"] and b["own"] and not b["stopping"] and b["from"] == "2026-12-01" and (b["done"], b["total"]) == (1, 4)
    assert client.post("/api/backfill", json={"from": "2026-11-01"}).status_code == 409     # one at a time
    assert _state(client)["from"] == "2026-12-01"
    for _ in range(3):      # double click, two tabs: a single signal, or it would not save
        assert client.delete("/api/backfill", headers=DEL).status_code == 204
    assert _state(client)["stopping"]
    settings.db_path.with_name("save").touch()
    backfill_job.stop(wait=15)
    b = _state(client)
    assert not b["running"] and b["outcome"] == "stopped" and b["result"]["replies"] == 2
    assert client.delete("/api/backfill", headers=DEL).status_code == 204       # already finished: no error
    assert client.post("/api/backfill", json={"from": "2026-12-01"}).status_code == 202     # it resumes


def test_import_started_by_hand_is_shown_but_not_stopped(client, settings):
    lock = backfill_job.take_lock(settings)
    backfill_job.write_state(settings, date(2026, 12, 1), 1, done=300)
    b = _state(client)
    assert b["running"] and not b["own"] and b["done"] == 300
    assert client.post("/api/backfill", json={"from": "2026-12-01"}).status_code == 409
    assert client.delete("/api/backfill", headers=DEL).status_code == 409
    assert backfill_job.take_lock(settings, patience=0) is None
    lock.close()
    assert _state(client)["outcome"] == "stopped"       # ended without saying how: process killed
    backfill_job.take_lock(settings, patience=0).close()    # reading the state does not hold the lock


def test_refused_requests(client, settings, monkeypatch):
    def status(day):
        return client.post("/api/backfill", json={"from": day}).status_code
    tomorrow = datetime.now(settings.tz).date() + timedelta(days=1)
    assert status("yesterday") == 400 and status(tomorrow.isoformat()) == 400
    with main._conn() as conn:
        db.set_state(conn, "complete_since", "2026-12-01")
    assert status("2026-12-01") == 400                  # already complete
    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, api_key=""))
    assert status("2026-11-01") == 409
    assert backfill_job._child is None


@pytest.mark.parametrize("empty", [True, False])
def test_run_sh_option_waits_for_the_first_sync_only_on_an_empty_database(settings, monkeypatch, empty):
    if not empty:
        with main._conn() as conn:
            db.set_state(conn, "tickets_updated_since", "2026-12-10T00:00:00Z")
    synced = []
    monkeypatch.setattr(main, "run_sync", lambda s, **k: synced.append(backfill_job._child))
    monkeypatch.setenv("BACKFILL_FROM", "2026-12-01")
    with logged_in() as client:
        _wait(lambda: (_state(client) or {}).get("step") == 2)
        _wait(lambda: synced)
        assert (synced[0] is None) is empty
    assert backfill_job.state(settings)["outcome"] == "stopped"     # closing the app saves


def test_terminal_follows_and_stops_the_import(client, monkeypatch, capsys):
    client.base_url = "http://testserver/api"
    sleep = time.sleep
    save = main.settings.db_path.with_name("save")
    save.unlink()       # the import does not end before the terminal has shown the stop
    pressed = []

    def ctrl_c(seconds):
        if pressed:
            save.touch()
            return sleep(0.05)
        _wait(lambda: backfill_job.state(main.settings)["step"] == 2)
        pressed.append(1)
        raise KeyboardInterrupt
    monkeypatch.setattr(follow_backfill.time, "sleep", lambda s: ctrl_c(s) if s == 2 else sleep(s))
    assert follow_backfill.follow(client, "2026-12-01") == 130
    out = capsys.readouterr().out
    assert "Replies 1/4  25%" in out and "stopping: saving" in out and "Import stopped" in out and "1 new ticket, 2 new replies" in out


def test_terminal_enters_as_admin_and_survives_a_server_error(settings, monkeypatch, capsys):
    allowed = []

    def handler(request):
        token = request.headers["cookie"].removeprefix("support-tide=")
        with main._conn() as conn:
            allowed.append(db.session_user(conn, auth._digest(token))["name"])
        return httpx.Response(200, json={"backfill": None}) if request.method == "GET" else httpx.Response(500, text="Internal")
    monkeypatch.setattr(sys, "argv", ["follow_backfill", "2026-12-01", "8000"])
    monkeypatch.setattr(follow_backfill, "get_settings", lambda: settings)
    assert follow_backfill.main(httpx.MockTransport(handler)) == 1
    assert "No administrator" in capsys.readouterr().out and not allowed
    with main._conn() as conn:
        db.create_user(conn, "Boss", "-", admin=True, must_change=False)
        assert follow_backfill.main(httpx.MockTransport(handler)) == 1
        assert "Server error" in capsys.readouterr().out and set(allowed) == {"Boss"}
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0     # when the command ends it does not stay open


def test_terminal_reports_a_refused_date(client, capsys):
    client.base_url = "http://testserver/api"
    assert follow_backfill.follow(client, "2099-01-01") == 1
    assert "future" in capsys.readouterr().out
