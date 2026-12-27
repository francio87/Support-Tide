import asyncio
import dataclasses
import threading
import time
from contextlib import closing
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from fastapi.testclient import TestClient

from app import VERSION, config, db, main
from .conftest import logged_in


@pytest.fixture()
def client(client, settings):
    conn = db.connect(settings.db_path)
    tz = settings.tz
    now = datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    created = now.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.upsert_agents(conn, [{"id": 1, "contact": {"name": "Anna"}}])
    db.upsert_tickets(conn, [
        {"id": 1, "created_at": created, "responder_id": 1, "updated_at": created},
        {"id": 2, "created_at": created, "responder_id": None, "updated_at": created},
    ], tz)
    db.replace_conversations(conn, 1, [
        {"id": 5, "user_id": 1, "created_at": created, "private": False, "source": 0, "incoming": False},
    ], tz, created)
    conn.close()
    return client


def test_today(client):
    r = client.get("/api/today?agents=1").json()
    assert [(a["agent_id"], a["total"]) for a in r["series"]] == [(1, 1)]
    assert r["taken"]["total"] == 1 and r["old"]["total"] == 0 and r["created"]["total"] == 1   # only Anna's
    r = client.get("/api/today").json()
    assert [a["agent_id"] for a in r["series"]] == [1]      # who worked
    assert r["created"]["total"] == 2 and r["unassigned"]["total"] == 1


def test_global(client):
    g = client.get("/api/global?granularity=month").json()
    assert g["all"]["total"] == 1 and g["created"]["total"] == 2 and g["unassigned"]["total"] == 1
    g = client.get("/api/global?agents=1&granularity=week&metric=worked").json()
    assert g["all"]["total"] == 1 and g["created"]["total"] == 1


def test_bad_params(client):
    for path in ("global?granularity=year", "global?from=2026-13-01", "work?from=0001-01-01&to=0001-01-02",
                 "work?from=9999-12-30&to=9999-12-31", "today?agents=abc", "global?metric=foo",
                 "today?date=2099-01-01", "today?date=yesterday", "heatmap?metric=nope"):
        assert client.get(f"/api/{path}").status_code == 400, path
    assert client.get(f"/api/work/tickets?agent={2**63}").status_code == 422


def test_other_sites_cannot_write(client):
    evil = {"origin": "https://evil.example"}
    for method, path in (("POST", "groups"), ("PUT", "groups/1"), ("PUT", "calendar/2026-12-19"), ("POST", "backfill"), ("PUT", "settings")):
        form = client.request(method, f"/api/{path}", content="name=x",
                              headers={"content-type": "application/x-www-form-urlencoded"})
        assert form.status_code == 415, path        # "simple" form from another site (no JSON)
        assert client.request(method, f"/api/{path}", json={}, headers=evil).status_code == 403, path
    for path in ("groups/1", "calendar/2026-12-19", "backfill"):
        assert client.delete(f"/api/{path}").status_code == 403, path       # the page's header is missing
        assert client.delete(f"/api/{path}", headers={"x-requested-with": "support-tide", **evil}).status_code == 403, path


def test_unknown_host_is_refused(client):
    evil = {"host": "evil.example:8000", "origin": "http://evil.example:8000"}      # DNS rebinding: Origin and Host are the same
    assert client.get("/api/status", headers=evil).status_code == 400
    assert client.post("/api/groups", json={"name": "x", "ids": [1]}, headers=evil).status_code == 400
    assert client.get("/api/groups").json() == []
    for host in ("localhost:8000", "127.0.0.1:5173", "[::1]:8000", "dash.example.it"):
        assert client.get("/api/status", headers={"host": host}).status_code == 200, host


@pytest.mark.parametrize("name, field", [
    ("SYNC_SECONDS", "sync_seconds"), ("MAX_REQUESTS_PER_MINUTE", "max_requests_per_minute"),
    ("QUOTA_RESERVE_PERCENT", "quota_reserve_percent"), ("QUOTA_RESERVE_OFF_HOURS", "quota_reserve_off_hours"),
    ("LOG_LEVEL", "log_level"), ("DB_PATH", "db_path"),
    ("TIMEZONE", "timezone"), ("HOLIDAYS", "holidays"), ("WORKDAYS", "workdays"), ("WORK_HOURS", "work_hours")])
def test_empty_setting_uses_the_default(monkeypatch, name, field):
    monkeypatch.delenv(name, raising=False)
    default = getattr(config.get_settings(), field)
    monkeypatch.setenv(name, " ")
    assert getattr(config.get_settings(), field) == default


def test_wrong_timezone_stops_the_startup(monkeypatch):
    monkeypatch.setenv("TIMEZONE", "Europe/Roma")
    with pytest.raises(ZoneInfoNotFoundError):
        config.get_settings()


def test_export_and_status(client, settings):
    r = client.get("/api/export.csv?agents=1")
    assert r.status_code == 200 and "period;Anna;total;tickets created;created unassigned" in r.text
    with closing(db.connect(settings.db_path)) as conn:
        db.upsert_agents(conn, [{"id": 1, "contact": {"name": "=1+1"}}])
    assert "period;'=1+1;total" in client.get("/api/export.csv?agents=1").text     # text, not an Excel formula
    st = client.get("/api/status").json()
    assert st["version"] == VERSION and st["timezone"] == "Europe/Rome" and st["configured"] is False
    assert st["conversations_backlog"] == 1


def test_security_headers(client):
    h = client.get("/api/status").headers
    assert "default-src 'self'" in h["content-security-policy"] and h["x-content-type-options"] == "nosniff"
    assert client.get("/docs").status_code == 404


def test_startup_sets_the_bots_and_shutdown_stops_a_running_sync(settings, monkeypatch):
    import time
    from app.freshdesk import StopRequested, limiter
    failed, started, stopped = (threading.Event() for _ in range(3))

    def endless_sync(_, **k):
        if not failed.is_set():
            failed.set()
            raise RuntimeError("Freshdesk is not answering")    # an error does not stop the next syncs
        started.set()
        try:
            while True:
                limiter.wait()
                time.sleep(0.01)
        except StopRequested:
            stopped.set()
            raise

    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, domain="x", api_key="k", sync_seconds=0, bot_agent_ids=[99]))
    monkeypatch.setattr(main, "run_sync", endless_sync)
    with TestClient(main.app):
        assert started.wait(2)
        with main._conn() as conn:
            assert db.get_state(conn, "bot_agent_ids") == "[99]"
    assert stopped.wait(2)


def test_a_cycle_spent_on_the_queue_is_followed_at_once_by_the_next(settings, monkeypatch):
    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, domain="x", api_key="k", sync_seconds=1))
    times, again = [], threading.Event()

    def long_sync(s, **kwargs):
        times.append(time.monotonic())
        if len(times) == 3:
            again.set()
        time.sleep(1.1)
        times.append(time.monotonic())
    monkeypatch.setattr(main, "run_sync", long_sync)
    with TestClient(main.app):
        assert again.wait(5)
    assert times[2] - times[1] < 0.5


def test_saved_settings_do_not_wait_for_the_next_cycle(settings, monkeypatch):
    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, sync_seconds=3600))     # not configured
    synced = threading.Event()
    monkeypatch.setattr(main, "run_sync", lambda s, **k: synced.set() if s.api_key == "k" else None)
    monkeypatch.setattr(main, "check_key", lambda domain, key: 200)
    with logged_in() as client:
        assert client.put("/api/settings", json={"FRESHDESK_DOMAIN": "x", "FRESHDESK_API_KEY": "k"}).status_code == 200
        assert synced.wait(3)


def test_equal_requests_share_the_calculation_until_the_data_changes(client, settings, monkeypatch):
    done, real = [], db.agent_names
    monkeypatch.setattr(db, "agent_names", lambda conn: done.append(1) or real(conn))
    monkeypatch.setattr(main.time, "time", lambda: 1e9)     # always the same minute
    ask = lambda day="2026-09-21": client.get(f"/api/work?from={day}&to={day}").json()
    first = ask()
    assert ask() == first and len(done) == 1
    ask("2026-09-22")
    assert len(done) == 2   # another question
    with closing(db.connect(settings.db_path)) as other:    # the import is another process: nobody tells the app
        db.set_override(other, date(2026, 9, 21), "closed", None)
    assert ask()["workdays"] == 0 and first["workdays"] == 1
    client.cookies.clear()
    assert TestClient(main.app).get("/api/work?from=2026-09-21&to=2026-09-21").status_code == 401   # the session is checked every time


def test_who_was_waiting_for_their_turn_gets_the_answer_calculated_meanwhile(settings, client):
    done = []
    answer = main.shared(lambda: done.append(1))

    def ask(arrived):
        async def run():
            main._arrived.set(arrived)
            await answer()
        asyncio.run(run())
    before = time.monotonic()
    ask(before)
    with closing(db.connect(settings.db_path)) as other:
        db.set_override(other, date(2026, 9, 21), "closed", None)
    ask(before)
    assert len(done) == 1
    ask(time.monotonic())   # it may be of the person who has just changed something
    assert len(done) == 2


def test_only_long_answers_are_compressed(client):
    encodings = [client.get(f"/api/{path}").headers.get("content-encoding") for path in ("calendar", "groups")]
    assert encodings == ["gzip", None]


def test_long_lists_of_agents_are_refused(client):
    assert client.get(f"/api/work?agents={','.join(['1'] * 500)}").status_code == 200       # one agent
    assert client.get(f"/api/work?agents={','.join(map(str, range(101)))}").status_code == 400
