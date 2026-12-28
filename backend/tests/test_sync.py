import dataclasses
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app import db, sync, workdays
from app.config import Settings
from app.freshdesk import FreshdeskClient, FreshdeskError

SETTINGS = Settings(domain="x", api_key="k", timezone="Europe/Rome", sync_seconds=60,
                    db_path=Path(":memory:"))


def _client(routes, calls):
    def handler(request):
        calls.append((request.method, request.url.path, dict(request.url.params)))
        status, body = routes(request)
        return httpx.Response(status, json=body)
    return FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))


def _routes(request):
    p, term = request.url.path, request.url.params.get("term")
    if p == "/api/v2/agents":
        return 403, {"code": "access_denied"}
    if p == "/api/v2/agents/me":
        return 200, {"id": 1, "contact": {"name": "Me", "email": "me@acme.it"}}
    if p == "/api/v2/agents/autocomplete":
        data = {"acme": [{"id": 1, "name": "Me", "email": "me@acme.it"},
                         {"id": 2, "name": "Anna", "email": "anna@acme.it"}],
                "ext": [{"id": 3, "name": "External", "email": "e@ext.com"}]}
        return 200, data.get(term, [])
    return 404, {}


def _ticket(id, responder):
    return {"id": id, "created_at": "2026-12-16T09:00:00Z", "responder_id": responder}


def test_agents_fallback_to_search_when_403():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_ticket(1, 2), _ticket(2, 3)], SETTINGS.tz)
    calls = []
    sync.sync_agents(conn, _client(_routes, calls), SETTINGS, force=True)
    names = {a["id"]: a["name"] for a in db.list_agents(conn)}
    assert names[2] == "Anna"
    assert names[3] == "Agent 3"                # different domain: not found
    assert db.placeholder_agent_ids(conn) == [3]
    assert {m for m, _, _ in calls} == {"GET"}
    assert ("GET", "/api/v2/agents/autocomplete", {"term": "acme"}) in calls


def test_extra_search_terms_fill_missing_names():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_ticket(1, 3)], SETTINGS.tz)
    s = dataclasses.replace(SETTINGS, agent_search_terms=["ext", "x"])  # "x" ignored (<2 letters)
    calls = []
    sync.sync_agents(conn, _client(_routes, calls), s, force=True)
    assert db.placeholder_agent_ids(conn) == []
    assert not any(c[2].get("term") == "x" for c in calls)
    assert db.get_state(conn, "agents_error") is None


def test_sync_conversations_reads_only_with_get_and_skips_deleted():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [dict(_ticket(1, 7), updated_at="2026-12-16T10:00:00Z"),
                             dict(_ticket(2, 7), updated_at="2026-12-16T10:00:00Z")], SETTINGS.tz)
    calls = []

    def routes(request):
        if request.url.path == "/api/v2/tickets/1/conversations":
            return 200, [{"id": 1, "user_id": 7, "created_at": "2026-12-16T09:30:00Z",
                          "private": False, "source": 0, "incoming": False}]
        return 404, {"code": "not_found"}

    steps = []
    assert sync.sync_conversations(conn, _client(routes, calls), SETTINGS, progress=steps.append) == 2
    assert steps == ["2026-12-16T10:00:00Z"] * 2        # moves on with the 404 ticket too
    assert db.conversations_count(conn) == 1
    assert db.conversations_backlog(conn) == 0          # the 404 ticket is not tried again either
    assert {m for m, _, _ in calls} == {"GET"}


def test_backfill_progress_printer(caplog, monkeypatch):
    from scripts.backfill import ProgressPrinter
    monkeypatch.setattr("time.monotonic", lambda: 10.0)  # computer just turned on
    p = ProgressPrinter(every=3600)
    p("tickets", 1, None)                 # first print
    p("tickets", 2, None)                 # too early: nothing
    p("tickets_done", 2, 2)
    p("conversations", 0, 4)
    p("conversations", 1, 4)              # too early: nothing
    p("conversations", 4, 4, "2026-12-16T10:00:00Z")    # completed: always prints
    out = caplog.text
    assert "List    1 ticket" in out and "List    2 tickets\n" not in out
    assert "List    2 tickets, complete" in out
    assert "Replies 4 tickets to read" in out
    assert "Replies 4/4 100% · 16/12/26" in out and "1/4" not in out


# --- fewer credits: only useful conversations are read -------------------------
def _tk(id, updated, responded=None, status=4, stats=True, **kw):
    t = {"id": id, "created_at": "2026-10-01T09:00:00Z", "responder_id": 7, "updated_at": updated,
         "status": status, **kw}
    return {**t, "stats": {"agent_responded_at": responded}} if stats else t


def _queue(conn):
    return sorted(r["id"] for r in db.tickets_needing_conversations(conn, 100))


def test_only_tickets_with_useful_replies_are_queued():
    conn = db.connect(":memory:")
    db.set_state(conn, "replies_since", "2026-12-01T00:00:00Z")
    upd = "2026-12-10T10:00:00Z"
    db.upsert_tickets(conn, [
        _tk(1, upd, None),                                  # never replied
        _tk(2, upd, "2026-11-20T10:00:00Z"),                # replied before the period
        _tk(3, upd, "2026-11-20T10:00:00Z", status=2),      # same but open: needed for the waiting customers
        _tk(4, upd, "2026-12-05T10:00:00Z"),                # replied in the period
        _tk(5, upd, stats=False),                           # unknown: it is read
        {**_tk(6, upd, stats=False), "stats": {"closed_at": None}},     # missing field: it is read
        # replied before the period, maybe by the bot, and handled in the period or before
        *({**_tk(id, upd, status=3), "stats": {"agent_responded_at": "2026-11-20T10:00:00Z", "pending_since": at}}
          for id, at in ((7, "2026-12-08T10:00:00Z"), (8, "2026-11-25T10:00:00Z"))),
    ], SETTINGS.tz)
    assert _queue(conn) == [3, 4, 5, 6, 7] and db.conversations_backlog(conn) == 5
    db.set_state(conn, "replies_since", "2026-11-01T00:00:00Z")     # import further back
    assert _queue(conn) == [2, 3, 4, 5, 6, 7, 8]


def test_ticket_is_read_again_only_after_a_new_reply():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T10:00:00Z", "2026-12-10T10:00:00Z")], SETTINGS.tz)
    assert _queue(conn) == [1]
    db.replace_conversations(conn, 1, [], SETTINGS.tz, "2026-12-10T10:00:00Z")
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T11:00:00Z", "2026-12-10T10:00:00Z")], SETTINGS.tz)
    assert _queue(conn) == []                                       # note or customer message
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T12:00:00Z", "2026-12-10T12:00:00Z")], SETTINGS.tz)
    assert _queue(conn) == [1]


def test_update_without_stats_is_always_read():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T10:00:00Z", None)], SETTINGS.tz)
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T10:00:00Z", stats=False)], SETTINGS.tz)
    assert _queue(conn) == []                                       # same update: stats still valid
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T11:00:00Z", stats=False, status=2)], SETTINGS.tz)
    assert _queue(conn) == [1]                                      # e.g. reopened by the customer


def test_open_tickets_are_always_read():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T10:00:00Z", None, status=2, fr_due_by="2026-12-11T10:00:00Z")],
                      SETTINGS.tz)
    assert _queue(conn) == [1]                      # reminders and notes, or opened by us with an outbound email
    db.replace_conversations(conn, 1, [], SETTINGS.tz, "2026-12-10T10:00:00Z")
    assert _queue(conn) == []
    [r] = db.open_tickets(conn)
    assert r["last_reply"] is None and not r["to_read"]


@pytest.mark.parametrize("code, still_open", [(404, 0), (403, 1)])
def test_unreadable_ticket_keeps_saved_replies(code, still_open):
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-10T10:00:00Z", stats=False, status=2)], SETTINGS.tz)
    db.replace_conversations(conn, 1, [{"id": 1, "user_id": 7, "created_at": "2026-12-10T09:30:00Z",
                                        "private": False, "source": 0}], SETTINGS.tz, "2026-12-10T10:00:00Z")
    db.upsert_tickets(conn, [_tk(1, "2026-12-11T10:00:00Z", stats=False, status=2), _tk(2, "2026-12-01T10:00:00Z", stats=False)], SETTINGS.tz)
    steps = []
    client = _client(lambda r: (code, {}) if "/1/" in r.url.path else (200, []), [])      # the other one can be read: it is not the key
    assert sync.sync_conversations(conn, client, SETTINGS, progress=steps.append) == len(steps) == 2
    assert db.conversations_count(conn) == 1 and _queue(conn) == [] and not sync._failed
    assert len(db.open_tickets(conn)) == still_open


@pytest.mark.parametrize("tickets, asked", [(1, 1), (5, 3)])
def test_a_key_that_cannot_read_the_replies_never_marks_a_ticket_as_read(tickets, asked):
    conn = db.connect(":memory:")
    day = "2026-12-1{}T10:00:00Z".format
    message = {"id": 1, "user_id": 7, "created_at": day(0), "private": False, "source": 0}
    db.upsert_tickets(conn, [_tk(9, day(0), stats=False), *(_tk(i, day(i), stats=False) for i in range(1, tickets + 1))], SETTINGS.tz)
    db.replace_conversations(conn, 9, [message], SETTINGS.tz, day(0))       # read with the previous key
    queue = list(range(1, tickets + 1))
    calls = []
    with pytest.raises(FreshdeskError, match=sync.KEY_CANNOT_READ):
        sync.sync_conversations(conn, _client(lambda r: (403, {}), calls), SETTINGS)
    assert len(calls) == asked and _queue(conn) == queue
    answer = lambda r: (200, [{**message, "id": 2, "created_at": day(1)}] if "/1/" in r.url.path else [])
    assert sync.sync_conversations(conn, _client(answer, []), SETTINGS) == tickets      # a key that can: nothing is missing
    assert _queue(conn) == [] and db.conversations_count(conn) == 2 and not sync._failed


def test_when_the_key_no_longer_sees_every_ticket_the_list_starts_again_from_the_last_check():
    conn, calls, answer = db.connect(":memory:"), [], {"ticket_scope": 1}
    check = lambda: sync.check_scope(conn, _client(lambda r: (200, answer), calls))
    check()
    check()
    assert len(calls) == 1 and db.get_state(conn, "scope_checked_at")       # once an hour
    checked, reached = "2026-12-14T10:00:00Z", "2026-12-14T10:50:00Z"
    db.set_state(conn, "scope_checked_at", checked)
    db.set_state(conn, "tickets_updated_since", reached)
    db.set_state(conn, "last_sync_at", "2026-12-14T10:59:00Z")
    answer["ticket_scope"] = 3
    for _ in range(2):      # at every update, until the key is right
        with pytest.raises(FreshdeskError, match=sync.KEY_SEES_PART):
            check()
        assert [db.get_state(conn, key) for key in ("tickets_updated_since", "scope_checked_at", "last_sync_at")] == [checked] * 3
    answer["ticket_scope"] = 1
    check()
    assert db.get_state(conn, "tickets_updated_since") == checked and db.get_state(conn, "scope_checked_at") != checked


def test_open_tickets_the_key_could_not_see_for_a_while_come_back_at_once():
    conn, scope = db.connect(":memory:"), {"ticket_scope": 1}
    open_ticket = _tk(1, "2026-12-14T10:00:00Z", status=2)

    def routes(request):
        path, seen = request.url.path, scope["ticket_scope"] == 1
        if path == "/api/v2/agents/me":
            return 200, scope
        if path == "/api/v2/search/tickets":
            return 200, {"total": int(seen), "results": [open_ticket] * seen}
        return (200, open_ticket) if seen else (403, {})

    def cycle():
        sync.check_scope(conn, _client(routes, []))
        sync.sync_open(conn, _client(routes, []), SETTINGS)
        return [t["id"] for t in db.open_tickets(conn)]

    assert cycle() == [1]
    scope["ticket_scope"] = 2
    db.set_state(conn, "overdue_synced_at", None)
    assert cycle() == []        # the permission was lost since the last check: the ticket looks deleted
    db.set_state(conn, "scope_checked_at", "2026-12-14T10:00:00Z")
    with pytest.raises(FreshdeskError, match=sync.KEY_SEES_PART):
        cycle()
    scope["ticket_scope"] = 1
    assert cycle() == [1]


def test_ticket_already_read_by_the_other_process_is_not_read_twice():
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(i, f"2026-12-1{i}T10:00:00Z", stats=False) for i in (1, 2, 3)], SETTINGS.tz)
    calls = []

    def routes(request):
        if len(calls) == 1:     # while the first is being read, the other process reads the last
            db.replace_conversations(conn, 3, [], SETTINGS.tz, "2026-12-13T10:00:00Z")
        return 200, []

    sync.sync_conversations(conn, _client(routes, calls), SETTINGS, oldest_first=True)
    assert [p for _, p, _ in calls] == ["/api/v2/tickets/1/conversations", "/api/v2/tickets/2/conversations"]
    # an older answer that arrives late does not replace the newer one
    late = {"id": 9, "user_id": 10, "created_at": "2026-12-13T09:00:00Z", "incoming": False, "private": False, "source": 0}
    assert db.replace_conversations(conn, 3, [late], SETTINGS.tz, "2026-12-13T09:00:00Z") == 0
    assert db.conversations_count(conn) == 0


@pytest.mark.parametrize("answer", [(500, {}), (200, {"message": "maintenance"}), (200, [{"id": 9, "user_id": 7, "source": 0}]), (200, [{"id": None, "incoming": True, "created_at": "2026-12-13T09:00:00Z"}])])
def test_a_failing_ticket_does_not_block_the_others(monkeypatch, answer):
    monkeypatch.setattr("app.freshdesk.time.sleep", lambda s: None)
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(i, f"2026-12-1{i}T10:00:00Z", stats=False) for i in (1, 2, 3)], SETTINGS.tz)
    calls = []
    client = _client(lambda r: answer if "/3/" in r.url.path else (200, []), calls)
    assert sync.sync_conversations(conn, client, SETTINGS) == 2 and _queue(conn) == [3]
    db.upsert_tickets(conn, [_tk(4, "2026-12-01T10:00:00Z", stats=False)], SETTINGS.tz)
    calls.clear()
    sync.sync_conversations(conn, client, SETTINGS)
    assert "/4/" in calls[0][1]                             # the one that failed goes to the end
    with pytest.raises(Exception):                          # it is the only one left: the page shows the error
        sync.sync_conversations(conn, client, SETTINGS)


def test_reading_stops_when_freshdesk_is_down(monkeypatch):
    monkeypatch.setattr("app.freshdesk.time.sleep", lambda s: None)
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(i, f"2026-12-1{i}T10:00:00Z", stats=False) for i in range(1, 7)], SETTINGS.tz)
    calls = []
    with pytest.raises(FreshdeskError):
        sync.sync_conversations(conn, _client(lambda r: (500, {}), calls), SETTINGS)
    assert len({p for _, p, _ in calls}) == 3


# --- backfill: resuming and extending ------------------------------------------
ROME = SETTINGS.tz
NOV, DEC = (sync._midnight_utc(sync.date(2026, m, 1), SETTINGS) for m in (11, 12))


def _ticket_list(updates):
    """Fake Freshdesk: tickets (id, updated_at) in ascending order, filtered by updated_since."""
    def routes(request):
        since = request.url.params["updated_since"]
        return 200, [_tk(i, u, None) for i, u in updates if u >= since]
    return routes


def test_import_resumes_from_the_last_saved_block(monkeypatch):
    monkeypatch.setattr(sync, "BATCH", 1)
    conn = db.connect(":memory:")
    calls = []
    updates = [(1, "2026-11-05T10:00:00Z"), (2, "2026-11-20T10:00:00Z")]

    def stop(phase, done, total, updated_at):
        if done == 2:
            raise KeyboardInterrupt

    try:
        sync.sync_tickets(conn, _client(_ticket_list(updates), calls), SETTINGS, NOV, stop)
    except KeyboardInterrupt:
        pass
    sync.sync_tickets(conn, _client(_ticket_list(updates), calls), SETTINGS, NOV)
    assert [c[2]["updated_since"] for c in calls] == ["2026-10-31T23:00:00Z", "2026-11-05T09:55:00Z"]
    assert all(c[2]["include"] == "stats" for c in calls)
    assert db.ticket_count(conn) == 2


@pytest.mark.parametrize("same_time", [False, True])
def test_ticket_updated_during_the_list_hides_no_other(monkeypatch, same_time):
    """A ticket updated between two pages moves to the end and the others shift by one place."""
    monkeypatch.setattr("app.freshdesk.PER_PAGE", 2)
    updated = {i: "2026-11-05T10:00:00Z" if same_time else f"2026-11-0{i}T10:00:00Z" for i in range(1, 7)}
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-10-01T10:00:00Z", stats=False, responder_id=9)], SETTINGS.tz)
    calls = []

    def handler(request):
        p = request.url.params
        found = sorted((u, i) for i, u in updated.items() if u >= p["updated_since"])
        first = (int(p["page"]) - 1) * 2
        if not calls and not same_time:
            updated[1] = "2026-11-20T10:00:00Z"
        calls.append(p["page"])
        return httpx.Response(200, json=[_tk(i, u, stats=False, responder_id=7 if u < "2026-11-20" else 8)
                                         for u, i in found[first:first + 2]],
                              headers={"link": '<x>; rel="next"'} if len(found) > first + 2 else {})

    sync.sync_tickets(conn, FreshdeskClient("x", "k", transport=httpx.MockTransport(handler)), SETTINGS, NOV)
    assert dict(conn.execute(f"SELECT id, {db.ISO('updated_at')} FROM tickets").fetchall()) == updated
    assert conn.execute("SELECT COUNT(*) FROM assignment_changes").fetchone()[0] == 1   # arrived twice, only one handover


def test_import_further_back_downloads_only_the_gap_and_recent_updates():
    conn = db.connect(":memory:")
    sync.mark_complete_since(conn, sync.date(2026, 12, 1))
    db.set_state(conn, "tickets_updated_since", "2026-12-20T10:00:00Z")
    calls = []
    updates = [(1, "2026-11-05T10:00:00Z"), (2, "2026-12-10T10:00:00Z"), (3, "2026-12-21T10:00:00Z")]
    assert sync.sync_tickets(conn, _client(_ticket_list(updates), calls), SETTINGS, NOV) == 2
    assert [r[0] for r in conn.execute("SELECT id FROM tickets ORDER BY id")] == [1, 3]   # 2 is already there
    assert db.get_state(conn, "tickets_updated_since") == "2026-12-21T10:00:00Z"
    assert db.get_state(conn, "replies_since") == "2026-10-31T23:00:00Z"
    calls.clear()
    sync.sync_tickets(conn, _client(_ticket_list(updates), calls), SETTINGS, DEC)          # already covered
    assert [c[2]["updated_since"] for c in calls] == ["2026-12-21T09:55:00Z"]
    assert db.get_state(conn, "replies_since") == "2026-10-31T23:00:00Z"


def test_stats_are_requested_only_after_a_long_pause():
    conn = db.connect(":memory:")
    db.set_state(conn, "tickets_updated_since", "2026-12-01T10:00:00Z")    # no recent tickets
    calls = []
    client = _client(_ticket_list([]), calls)
    for synced, expected in ((None, True), ("2026-12-01T10:00:00Z", True), (db._now(), False)):
        db.set_state(conn, "last_sync_at", synced)
        sync.sync_tickets(conn, client, SETTINGS)
        assert ("include" in calls[-1][2]) is expected


def test_first_start_interrupted_restarts_from_the_same_day():
    conn = db.connect(":memory:")
    calls = []
    client = _client(_ticket_list([]), calls)
    sync.sync_tickets(conn, client, SETTINGS)
    first = db.parse_utc(calls[0][2]["updated_since"])
    assert db.parse_utc(db.get_state(conn, "tickets_updated_since")) == first
    assert db.get_state(conn, "complete_since") is not None


def test_off_hours_follow_hours_days_and_calendar(settings):
    conn = db.connect(settings.db_path)
    chosen = lambda **changes: sync._off_hours(dataclasses.replace(SETTINGS, db_path=settings.db_path, **changes))
    off = chosen()
    at = lambda day, hour: sync.datetime(2026, 12, day, hour, tzinfo=ROME)
    assert not off(at(16, 7)) and not off(at(16, 19))               # Wednesday
    assert off(at(16, 6)) and off(at(16, 20)) and off(at(19, 10))   # night, Saturday
    db.set_override(conn, sync.date(2026, 12, 19), "work", None)
    db.set_override(conn, sync.date(2026, 12, 16), "closed", None)
    assert not off(at(19, 10)) and off(at(16, 10))
    always = chosen(work_hours=(0, 24), workdays=workdays.WEEKDAYS)
    assert not any(always(at(20, hour)) for hour in range(24)) and always(at(16, 10))       # the Calendar still wins
    night = chosen(work_hours=(22, 6))      # Friday's shift ends on Saturday morning, Sunday's does not exist
    assert [night(at(*t)) for t in ((18, 21), (18, 22), (19, 5), (19, 6), (21, 5), (21, 22))] == [True, False, False, True, True, False]


@pytest.mark.parametrize("oldest_first, order", [(False, [2, 3, 1]), (True, [2, 1, 3])])
def test_open_tickets_are_read_first(oldest_first, order):
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [_tk(1, "2026-12-11T10:00:00Z", stats=False),
                             _tk(2, "2026-12-12T10:00:00Z", stats=False, status=2),
                             _tk(3, "2026-12-13T10:00:00Z", stats=False)], SETTINGS.tz)
    assert [r["id"] for r in db.tickets_needing_conversations(conn, 10, oldest_first)] == order


def test_status_date_is_asked_once_for_open_tickets_and_again_when_reopened():
    conn = db.connect(":memory:")
    day = "2026-12-1{}T10:00:00Z".format
    db.upsert_tickets(conn, [_tk(1, day(0), stats=False, status=2), _tk(2, day(0), stats=False, status=3),
                             _tk(3, day(0), stats=False, status=2)], SETTINGS.tz)
    calls = []

    def routes(request):
        if request.url.path.endswith("/3"):
            return 404, {}
        t = _tk(1, day(1), status=2)
        return 200, {**t, "stats": {"agent_responded_at": None, "status_updated_at": day(1)}}

    client = _client(routes, calls)
    sync.sync_status_dates(conn, client, SETTINGS)
    db.upsert_tickets(conn, [_tk(1, day(2), stats=False, status=2)], SETTINGS.tz)   # updated, still open
    sync.sync_status_dates(conn, client, SETTINGS)
    assert sorted(c[1:] for c in calls) == [(f"/api/v2/tickets/{i}", {"include": "stats"}) for i in (1, 3)]
    assert db.open_tickets(conn)[0]["status_since"] == day(1)
    db.upsert_tickets(conn, [_tk(1, day(3), stats=False, status=3)], SETTINGS.tz)
    db.upsert_tickets(conn, [_tk(1, day(4), stats=False, status=2)], SETTINGS.tz)
    assert [r["id"] for r in db.tickets_without_dates(conn)] == [1]


def test_the_nightly_check_finds_what_the_updates_lost_and_corrects_the_past(monkeypatch):
    at = "2026-12-{:02}T10:00:00Z".format
    reply = lambda id, day, incoming=False: {"id": id, "user_id": 50 if incoming else 7, "incoming": incoming, "created_at": at(day), "private": False, "source": 0}
    talks = {1: [reply(11, 14)], 2: [reply(21, 14), reply(22, 15, True), reply(23, 16)], 3: [reply(31, 15)], 4: [reply(41, 14), reply(42, 15), reply(43, 16)]}
    listed = [_tk(id, c[-1]["created_at"], c[-1]["created_at"]) for id, c in talks.items()]
    listed.sort(key=lambda t: t["updated_at"])
    conn, calls = db.connect(":memory:"), []
    db.upsert_tickets(conn, [listed[0], _tk(2, at(14), at(14)), listed[-1]], SETTINGS.tz)
    for id, known in ((1, 1), (2, 1), (4, 2)):      # 2 is an old version, 3 is missing, 4 is up to date but without its last reply
        db.replace_conversations(conn, id, talks[id][:known], SETTINGS.tz, talks[id][-1]["created_at"] if id == 4 else at(14))
    for key, value in ("complete_since", "2026-12-10"), ("replies_since", at(10)), ("tickets_updated_since", at(17)), ("checked_at", at(17)):
        db.set_state(conn, key, value)
    assert _queue(conn) == []       # nobody would notice

    def check(day, hour):
        monkeypatch.setattr(sync, "_utcnow", lambda: datetime(2026, 12, day, hour, tzinfo=timezone.utc))
        calls.clear()
        routes = lambda r: (200, listed if r.url.path == "/api/v2/tickets" else talks[int(r.url.path.split("/")[4])])
        sync.nightly_check(conn, _client(routes, calls), SETTINGS, lambda now: now.hour >= 19)
        return [path.removeprefix("/api/v2") for _, path, _ in calls]

    assert check(18, 12) == [] and check(17, 23) == []      # working hours, and less than a day after the last one
    assert sorted(check(18, 20)) == ["/tickets", "/tickets/2/conversations", "/tickets/3/conversations", "/tickets/4/conversations"]
    work = [tuple(r) for r in conn.execute("SELECT day - (SELECT MIN(day) FROM work), ticket_id, is_new, reopened FROM work ORDER BY 2, 1")]
    assert work == [(0, 1, 1, None), (0, 2, 1, None), (2, 2, 0, 1), (1, 3, 1, None), (0, 4, 1, None), (1, 4, 0, 0), (2, 4, 0, 0)]
    assert check(18, 21) == [] and check(19, 20) == ["/tickets"]        # once a night; now everything is the same
    assert check(20, 12) == [] and check(21, 21) == ["/tickets"]
    assert check(23, 12) == [] and check(23, 22) == ["/tickets"]


def test_the_check_is_done_anyway_when_there_is_no_time_outside_working_hours(monkeypatch):
    conn, calls, start = db.connect(":memory:"), [], datetime(2026, 12, 14, 9, tzinfo=timezone.utc)
    for key, value in ("complete_since", "2026-12-10"), ("tickets_updated_since", "2026-12-14T08:00:00Z"):
        db.set_state(conn, key, value)
    for hours, asked in ((0, 0), (24, 0), (47, 0), (48, 1), (72, 1), (96, 2)):
        monkeypatch.setattr(sync, "_utcnow", lambda: start + timedelta(hours=hours))
        sync.nightly_check(conn, _client(lambda r: (200, []), calls), SETTINGS, lambda now: False)
        assert len(calls) == asked, hours
