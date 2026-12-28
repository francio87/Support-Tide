import dataclasses
import fcntl
import json
import signal
import sys
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app import backfill_job, db, freshdesk, sync
from app.freshdesk import FreshdeskClient, StopRequested, limiter
from scripts import backfill
from tests.test_sync import SETTINGS, _tk


@pytest.fixture()
def run(tmp_path, monkeypatch):
    """Runs the command with a fake Freshdesk; restores the signals at the end."""
    settings = dataclasses.replace(SETTINGS, db_path=tmp_path / "t.db", max_requests_per_minute=1_000_000)
    monkeypatch.setattr(backfill, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["backfill", "--from", "2026-12-01"])
    for module in (backfill, sync):
        monkeypatch.setattr(module, "first_complete_day", lambda s: date(2026, 11, 1))  # does not depend on today
    old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}

    def go(handler):
        monkeypatch.setattr(sync, "FreshdeskClient",
                            lambda *a: FreshdeskClient(*a, transport=httpx.MockTransport(handler)))
        return backfill.main(), db.connect(settings.db_path)

    go.db_path = settings.db_path  # pyright: ignore[reportFunctionMemberAccess]
    yield go
    for s, h in old.items():
        signal.signal(s, h)


def _saved(run):
    return json.loads(run.db_path.with_name("backfill.json").read_text())


def _reply(id):
    return {"id": id, "user_id": 7, "created_at": "2026-12-05T10:00:00Z", "private": False, "source": 0,
            "incoming": False}


def _api(on_conversation=lambda ticket_id: None):
    def handler(request):
        path = request.url.path
        if path == "/api/v2/tickets":
            return httpx.Response(200, json=[_tk(i, f"2026-12-0{i}T10:00:00Z", f"2026-12-0{i}T10:00:00Z")
                                             for i in (5, 6, 7)])
        if path.endswith("/conversations"):
            ticket_id = int(path.split("/")[-2])
            on_conversation(ticket_id)
            return httpx.Response(200, json=[_reply(ticket_id)])
        if path == "/api/v2/search/tickets":
            return httpx.Response(200, json={"total": 0, "results": []})
        return httpx.Response(200, json=[{"id": 7, "name": "Anna"}] if path == "/api/v2/agents" else {})
    return handler


def test_completed_import_reports_changes_or_that_there_were_none(run, caplog):
    api, paths = _api(), []
    code, conn = run(lambda request: paths.append(request.url.path) or api(request))
    assert paths[:2] == ["/api/v2/agents/me", "/api/v2/tickets"]    # with little quota the first request may be the only one of the cycle
    assert code == 0 and db.get_state(conn, "complete_since") == "2026-12-01"
    assert "Import completed" in caplog.text and "archived" not in caplog.text
    assert "[+] 3 new tickets, 3 new replies" in caplog.text
    assert _saved(run) == {"from": "2026-12-01", "step": 0, "done": None, "total": None, "day": None, "seconds_left": None,
                           "outcome": "done", "error": None,
                           "result": {"checked": 3, "tickets": 3, "replies": 3, "verified": "2026-12-01"}}
    assert backfill_job.describe(_saved(run)) == "3 tickets checked: 3 new tickets, 3 new replies. Data verified since 01/12/2026"
    db.set_state(conn, "complete_since", "2026-12-20")      # like an import stopped before the date moved
    run(_api())
    assert backfill_job.describe(_saved(run)).endswith("tickets checked, all already here. Data verified since 01/12/2026")


def test_with_a_key_that_sees_only_some_tickets_nothing_is_imported(run):
    api, me = _api(), {"ticket_scope": 2}
    handler = lambda request: httpx.Response(200, json=me) if request.url.path == "/api/v2/agents/me" else api(request)
    code, conn = run(handler)
    assert code == 1 and sync.KEY_SEES_PART in (db.get_state(conn, "last_error") or "")
    assert db.ticket_count(conn) == 0 and db.get_state(conn, "complete_since") is None
    me["ticket_scope"] = 1
    code, conn = run(handler)
    assert code == 0 and db.ticket_count(conn) == 3 and db.get_state(conn, "last_error") is None


def test_days_are_complete_when_the_server_reads_the_last_replies(run, monkeypatch):
    """Import stopped after the list: the normal sync finishes it, and the date moves without another import."""
    monkeypatch.setattr(sync.sync_conversations, "__defaults__", (1, None, False, 0, lambda: False))      # one ticket per cycle
    code, conn = run(_api(lambda ticket_id: ticket_id == 5 and signal.raise_signal(signal.SIGTERM)))
    assert code == 130 and db.get_state(conn, "complete_since") is None
    limiter.stop_requested = False
    db.set_state(conn, "last_sync_at", db._now())
    sync.run_sync(backfill.load_settings())
    assert db.conversations_backlog(conn) == 1 and db.get_state(conn, "complete_since") is None     # one is missing
    sync.run_sync(backfill.load_settings())
    assert db.conversations_backlog(conn) == 0
    assert db.get_state(conn, "complete_since") == "2026-12-01" and db.get_state(conn, "complete_pending") is None


def test_list_stopped_halfway_never_marks_the_days(run):
    stops = [limiter.request_stop]

    def handler(request):
        if request.url.path == "/api/v2/tickets" and stops:
            stops.pop()()       # during the first page of two
            return httpx.Response(200, json=[_tk(5, "2026-12-05T10:00:00Z")], headers={"link": '<x>; rel="next"'})
        return _api()(request)
    code, conn = run(handler)
    limiter.stop_requested = False
    sync.run_sync(backfill.load_settings())
    assert code == 130 and db.conversations_backlog(conn) == 0
    assert db.get_state(conn, "complete_since") is None and db.get_state(conn, "complete_pending") is None


def test_days_with_archived_tickets_are_not_marked_complete(run, caplog, monkeypatch):
    for module in (backfill, sync):
        monkeypatch.setattr(module, "first_complete_day", lambda s: date(2026, 12, 4))
    code, conn = run(_api())
    assert code == 0 and db.ticket_count(conn) == 3
    assert db.get_state(conn, "complete_since") == "2026-12-04"
    assert "before 04/12/2026" in caplog.text


def test_first_complete_day_is_inside_the_archive_limit():
    assert datetime.now(SETTINGS.tz).date() - sync.first_complete_day(SETTINGS) == timedelta(days=119)


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_signal_saves_the_current_ticket_and_stops(run, caplog, sig):
    code, conn = run(_api(lambda ticket_id: ticket_id == 6 and signal.raise_signal(sig)))
    assert code == 130
    assert db.conversations_count(conn) == 2 and db.conversations_backlog(conn) == 1    # number 6 is saved
    assert db.get_state(conn, "complete_since") is None                                 # it is not complete
    assert db.get_state(conn, "last_error") is None
    assert "Import stopped" in caplog.text and "--backfill 2026-12-01" in caplog.text
    assert _saved(run)["outcome"] == "stopped" and backfill_job.describe(_saved(run)) == "3 new tickets, 2 new replies"
    limiter.stop_requested = False
    code, conn = run(_api())
    assert code == 0 and db.conversations_count(conn) == 3


def test_error_is_reported_without_traceback(run, caplog):
    code, _ = run(lambda request: httpx.Response(400, json={}))
    assert code == 1 and "Import stopped by an error" in caplog.text and "Traceback" not in caplog.text
    assert _saved(run)["outcome"] == "error" and "400" in _saved(run)["error"]


def test_replies_are_read_even_if_the_search_of_freshdesk_is_down(run, monkeypatch):
    monkeypatch.setattr("app.freshdesk.time.sleep", lambda s: None)
    code, conn = run(lambda request: httpx.Response(503) if "search" in request.url.path else _api()(request))
    assert code == 0 and db.conversations_count(conn) == 3


def test_failed_write_is_not_saved_halfway(run):
    """The replies of a ticket are deleted and written again: if writing fails, the previous ones stay."""
    _, conn = run(_api())

    def handler(request):
        if request.url.path == "/api/v2/tickets":
            return httpx.Response(200, json=[_tk(5, "2026-12-08T10:00:00Z", stats=False)])
        if request.url.path.endswith("/conversations"):
            return httpx.Response(200, json=[{"id": None, "incoming": True, "created_at": "2026-12-08T09:00:00Z"}])
        return _api()(request)
    code, conn = run(handler)
    assert code == 1 and "IntegrityError" in (db.get_state(conn, "last_error") or "")
    assert db.conversations_count(conn) == 3


def test_import_and_server_keep_the_same_reserve_but_the_import_stops_before_and_waits(run):
    seen = {}

    def handler(request):
        seen.update(reserve=limiter.reserve_percent, low=limiter.off_hours_percent, more=limiter.sync_percent, speed=limiter.per_minute, block=limiter.max_block, off=limiter.off_hours)
        return _api()(request)
    run(handler)
    assert seen["reserve"] == 40 and seen["low"] == 10 and seen["more"] == 10 and seen["speed"] == 800_000 and seen["block"] == float("inf") and seen["off"]
    sync.run_sync(backfill.load_settings())
    assert seen["speed"] == 1_000_000
    with backfill_job.take_lock(backfill.load_settings()):      # together, never more than the requests per minute
        sync.run_sync(backfill.load_settings())
        assert seen["speed"] == pytest.approx(200_000)
    sync.run_sync(dataclasses.replace(backfill.load_settings(), quota_reserve_percent=55, quota_reserve_off_hours=25))
    assert seen["reserve"] == 55 and seen["low"] == 25 and seen["more"] == 0 and seen["block"] == 30.0 and seen["off"]
    assert limiter.off_hours        # "Refresh agents" comes between two syncs


def test_during_an_import_the_server_reads_only_todays_tickets(run):
    """The others are for the import: here they would use up the part of the quota it leaves for the updates."""
    settings, asked = backfill.load_settings(), []
    now = datetime.now(timezone.utc)
    conn = db.connect(run.db_path)
    old_open = _tk(3, "2026-12-01T10:00:00Z", stats=False, status=2)
    db.upsert_tickets(conn, [_tk(1, "2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z"), _tk(2, now.isoformat(), now.isoformat()), old_open],
                      settings.tz)
    db.set_state(conn, "tickets_updated_since", now.isoformat())
    db.set_state(conn, "replies_since", "2026-12-01T00:00:00Z")      # the import has listed them and has not read them yet
    api = _api(asked.append)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(sync, "FreshdeskClient", lambda *a: FreshdeskClient(*a, transport=httpx.MockTransport(
            lambda r: asked.append(r.url.path) or (httpx.Response(200, json=[]) if r.url.path == "/api/v2/tickets"
                                                   else httpx.Response(200, json={"total": 1, "results": [old_open]}) if "/search/" in r.url.path
                                                   else httpx.Response(404) if r.url.path == "/api/v2/tickets/3" else api(r)))))
        with backfill_job.take_lock(settings):
            sync.run_sync(settings)
        assert 2 in asked and not {1, 3} & set(asked) and "/api/v2/tickets/3" not in asked
        sync.run_sync(settings)
    assert {1, 3} <= set(asked)


def test_with_few_requests_per_minute_the_updates_still_finish_during_an_import(run, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(sync.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(freshdesk.RateLimiter, "sleep", lambda self, s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(sync, "FreshdeskClient", lambda *a: FreshdeskClient(*a, transport=httpx.MockTransport(_api())))
    settings = dataclasses.replace(backfill.load_settings(), max_requests_per_minute=5)
    with backfill_job.take_lock(settings):      # the part of the server would be 1 a minute: it gives up beyond 30 seconds
        sync.run_sync(settings)
    assert db.get_state(db.connect(settings.db_path), "last_sync_at")


def test_the_server_leaves_the_queue_to_ask_for_news_and_the_import_does_not(run, monkeypatch):
    """With little quota each reading waits: the queue of an import stopped halfway would keep the server busy for half an hour."""
    clock, read, imports = [0.0], [], []
    monkeypatch.setattr(sync.time, "monotonic", lambda: clock[0])

    def reading(ticket_id):
        read.append(ticket_id)
        clock[0] += 40 if ticket_id < 20 else 0
        if ticket_id == 23:
            imports.append(backfill_job.take_lock(backfill.load_settings()))
    code, conn = run(_api(reading))
    assert code == 0 and len(read) == 3
    read.clear()
    day = "2026-12-08T10:00:00Z"
    db.upsert_tickets(conn, [_tk(i, day, day) for i in (11, 12, 13)], SETTINGS.tz)
    sync.run_sync(backfill.load_settings())
    assert len(read) == 2 and db.conversations_backlog(conn) == 1       # SYNC_SECONDS = 60
    sync.run_sync(backfill.load_settings())
    assert sorted(read) == [11, 12, 13]
    # an import that starts meanwhile has its own requests per minute: this cycle, which has them all, must not go on
    db.upsert_tickets(conn, [_tk(i, day := f"2026-12-{i - 14:02}T10:00:00Z", day) for i in (21, 22, 23)], SETTINGS.tz)
    read.clear()
    sync.run_sync(backfill.load_settings())
    imports[0].close()
    assert read == [23] and db.get_state(conn, "last_sync_ok") == "1"


def test_progress_is_reported_at_most_once_a_second(monkeypatch):
    clock = iter([10.0, 10.5, 11.0, 11.0, 73.0, 74.0])
    monkeypatch.setattr(backfill.time, "monotonic", lambda: next(clock))
    seen = []
    p = backfill.ProgressPrinter(every=1e9, report=lambda step, **progress: seen.append({"step": step, **progress}))
    p("tickets", 1, None)
    p("tickets", 2, None)
    p("tickets", 3, None, "2026-12-05T10:00:00Z")
    p("conversations", 0, 4)
    p("conversations", 2, 4, "2026-12-05T10:00:00Z")
    assert seen[1] == {"step": 1, "done": 3, "total": None, "day": "2026-12-05", "seconds_left": None}
    assert seen[3] == {"step": 2, "done": 2, "total": 4, "day": "2026-12-05", "seconds_left": 62}
    assert [backfill_job.describe(s) for s in seen] == [
        "1 ticket", "3 tickets · 05/12/26", "4 tickets to read", "2/4  50% · 05/12/26 · 1m 02s left"]
    limiter.slow_interval = 40
    p("conversations", 3, 4)
    assert seen[-1]["seconds_left"] == 40       # 21 at the pace so far


def test_second_backfill_is_refused(run, caplog):
    backfill_job.write_state(backfill.load_settings(), date(2026, 11, 1), 1, done=300)
    with open(run.db_path.with_name("backfill.lock"), "w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        assert backfill.main() == 1
    assert "import is already running" in caplog.text
    assert _saved(run)["from"] == "2026-11-01"      # it does not erase the state of the other one


def test_stop_while_waiting_for_quota_is_immediate(monkeypatch):
    monkeypatch.setattr(freshdesk.time, "sleep", lambda s: limiter.request_stop())  # signal during the wait
    with pytest.raises(StopRequested):
        limiter.sleep(3600)


def test_stop_during_the_list_saves_what_was_downloaded():
    conn = db.connect(":memory:")

    def handler(request):
        limiter.request_stop()      # signal during the first page
        return httpx.Response(200, json=[_tk(1, "2026-12-05T10:00:00Z")], headers={"link": '<x>; rel="next"'})

    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    with pytest.raises(StopRequested):
        sync.sync_tickets(conn, client, SETTINGS, datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert db.ticket_count(conn) == 1 and "2026-12-05" in (db.get_state(conn, "backfill_progress") or "")


def test_changes_count_only_real_differences():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-05T10:00:00Z")], SETTINGS.tz)
    db.replace_conversations(conn, 1, [_reply(1), _reply(2)], SETTINGS.tz, "2026-12-05T10:00:00Z")
    conn.changes.clear()
    db.upsert_tickets(conn, [_tk(1, "2026-12-05T10:00:00Z")], SETTINGS.tz)      # identical
    db.replace_conversations(conn, 1, [_reply(2), _reply(3)], SETTINGS.tz, "2026-12-05T10:00:00Z")
    db.upsert_tickets(conn, [_tk(1, "2026-12-06T10:00:00Z")], SETTINGS.tz)
    assert +conn.changes == {"tickets_updated": 1, "replies_added": 1, "replies_removed": 1}
