import dataclasses

import httpx
import pytest

from app import db, main, sync
from app.freshdesk import FreshdeskClient

PAST, FUTURE = "2026-12-15T12:00:00Z", "2026-12-20T12:00:00Z"


def ticket(id, status=2, responder=7, due=FUTURE, fr_due=FUTURE, updated="2026-12-16T10:00:00Z", **kw):
    return {"id": id, "created_at": "2026-12-14T09:00:00Z", "updated_at": updated, "status": status,
            "responder_id": responder, "subject": f"Problem {id}", "due_by": due, "fr_due_by": fr_due,
            "priority": 3, **kw}


def test_sync_open_uses_search_with_get_only():
    conn = db.connect(":memory:")
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.params["query"] == '"status:2"'
        return httpx.Response(200, json={"total": 1, "results": [ticket(9, due=PAST)]})

    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    s = dataclasses.replace(main.settings, db_path=":memory:")
    sync.sync_open(conn, client, s, force=True)
    assert [(r.method, r.url.path) for r in calls] == [("GET", "/api/v2/search/tickets")]
    assert db.get_state(conn, "overdue_synced_at") is not None
    assert db.get_state(conn, "open_over_limit") is None
    assert db.ticket_count(conn) == 1


@pytest.mark.parametrize("total, visible, pages, over_limit", [
    (28, [24], 1, None),            # tickets we cannot see: no extra empty page
    (54, [30, 20], 2, None),
    (54, [26, 24], 2, None),        # short first page: the second is read anyway
    (310, [30] * 10, 10, "310"),    # over the Freshdesk maximum
])
def test_open_search_stops_at_declared_total(total, visible, pages, over_limit):
    conn = db.connect(":memory:")
    calls = []

    def handler(request):
        page = int(request.url.params["page"])
        calls.append(page)
        return httpx.Response(200, json={"total": total, "results": [
            ticket(page * 100 + i, due=PAST) for i in range(visible[page - 1])]})

    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    sync.sync_open(conn, client, main.settings, force=True)
    assert calls == list(range(1, pages + 1))
    assert db.ticket_count(conn) == sum(visible)
    assert db.get_state(conn, "open_over_limit") == over_limit


def test_a_ticket_closed_between_two_pages_of_the_search_does_not_hide_another():
    conn, on_freshdesk, calls = db.connect(":memory:"), list(range(1, 48)), []

    def handler(request):
        page = int(request.url.params["page"])
        calls.append(page)
        answer = {"total": len(on_freshdesk), "results": [ticket(id) for id in on_freshdesk[(page - 1) * 30:page * 30]]}
        if calls == [1]:
            on_freshdesk.remove(5)      # number 31 moves to the page already read
        return httpx.Response(200, json=answer)

    sync.sync_open(conn, FreshdeskClient("x", "k", transport=httpx.MockTransport(handler)), main.settings, force=True)
    assert calls == [1, 2, 1, 2]
    assert [r["id"] for r in conn.execute("SELECT id FROM tickets ORDER BY id")] == on_freshdesk


@pytest.mark.parametrize("total, left", [(1, [1, 5]), (400, [1, 2, 3, 4, 5, 6])])
def test_open_tickets_no_longer_on_freshdesk_are_dropped(total, left):
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [ticket(i) for i in range(1, 7)], main.settings.tz)
    # the search only finds 1; requested by number, deleted and spam tickets answer 200 with their old status
    by_id = {2: {"deleted": True}, 3: {"spam": True}, 5: {"spam": False}, 6: {"status": 4}}
    asked = []

    def handler(request):
        if request.url.path == "/api/v2/search/tickets":
            return httpx.Response(200, json={"total": total, "results": [ticket(1)]})
        id = int(request.url.path.split("/")[-1])
        asked.append(id)
        return httpx.Response(200, json=ticket(id, **by_id[id])) if id in by_id else httpx.Response(404, json={})

    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    sync.sync_open(conn, client, main.settings, force=True)
    assert [r["id"] for r in db.open_tickets(conn)] == left
    assert asked == ([2, 3, 4, 5, 6] if total == 1 else [])     # incomplete list: no extra requests
    if total == 1:
        assert [r[0] for r in conn.execute("SELECT status FROM tickets ORDER BY id")] == [2, None, None, None, 2, 4]


def test_a_failing_ticket_does_not_stop_the_other_checks(monkeypatch):
    monkeypatch.setattr("app.freshdesk.time.sleep", lambda s: None)
    conn = db.connect(":memory:")
    db.upsert_tickets(conn, [ticket(i) for i in (1, 2)], main.settings.tz)

    def handler(request):
        if request.url.path == "/api/v2/search/tickets":
            return httpx.Response(200, json={"total": 0, "results": []})
        failing = request.url.path.endswith("/1")
        return httpx.Response(500) if failing else httpx.Response(200, json=ticket(2, status=4))

    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    sync.sync_open(conn, client, main.settings, force=True)
    assert [r["id"] for r in db.open_tickets(conn)] == [1]
    sync.sync_status_dates(conn, client, main.settings)
    assert [r["id"] for r in db.tickets_without_dates(conn)] == [1]            # asked again in the next cycle
