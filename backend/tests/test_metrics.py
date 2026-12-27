"""Metrics on public replies: first touch, tickets worked, replies sent."""
from datetime import date
from zoneinfo import ZoneInfo

from app import db, stats

ROME = ZoneInfo("Europe/Rome")
TODAY = date(2026, 12, 16)


def conv(id, user, when, private=False, source=0, incoming=False):
    return {"id": id, "user_id": user, "created_at": when, "private": private,
            "source": source, "incoming": incoming}


def setup():
    conn = db.connect(":memory:")
    # ticket 1 created yesterday, assigned to 7
    db.upsert_tickets(conn, [{"id": 1, "created_at": "2026-12-15T09:00:00Z", "responder_id": 7,
                              "updated_at": "2026-12-16T14:00:00Z"},
                             {"id": 2, "created_at": "2026-12-14T09:00:00Z", "responder_id": 7,
                              "updated_at": "2026-12-16T14:00:00Z"}], ROME)
    db.replace_conversations(conn, 1, [
        conv(10, 7, "2026-12-16T08:00:00Z", private=True, source=2),   # internal note: does not count
        conv(11, 99, "2026-12-16T08:30:00Z", incoming=True),            # customer: ignored
        conv(12, 7, "2026-12-16T10:05:00Z"),                            # 1st public reply: 11 local time
        conv(13, 7, "2026-12-16T13:10:00Z"),                            # 2nd reply on the same day
    ], ROME, "2026-12-16T14:00:00Z")
    db.replace_conversations(conn, 2, [
        conv(20, 7, "2026-12-15T10:00:00Z"),                            # first touch yesterday
        conv(21, 7, "2026-12-16T10:30:00Z"),                            # worked today too
        conv(22, 8, "2026-12-16T12:00:00Z"),                            # another agent, their 1st reply
    ], ROME, "2026-12-16T14:00:00Z")
    return conn


def test_daily_taken_worked_and_replies():
    conn = setup()
    found = {m: {(r["day"][-2:], r["responder_id"]): r["n"]
                 for r in db.metric_daily_rows(conn, m, date(2026, 12, 15), TODAY)} for m in ("taken", "worked", "replies")}
    assert found == {
        "taken": {("15", 7): 1, ("16", 7): 1, ("16", 8): 1},    # ticket 1, opened yesterday, gets its first touch today
        "worked": {("15", 7): 1, ("16", 7): 2, ("16", 8): 1},   # distinct tickets: the two replies to number 1 count as one
        "replies": {("15", 7): 1, ("16", 7): 3, ("16", 8): 1},  # only the public ones
    }


def test_hourly_taken_and_worked():
    conn = setup()
    hourly = lambda m, ids: stats.metric_hourly(db.metric_hourly_rows(conn, m, TODAY), m, ids, current_hour=15)
    [a] = hourly("worked", [7])["series"]
    assert a["hourly"][11] == 2 and a["hourly"][14] == 1   # 11:05, 11:30 local time; 14:10
    assert a["cumulative"][11] == 2 and a["cumulative"][14] == 2 and a["total"] == 2    # distinct tickets
    taken = hourly("taken", [7, 8])
    assert taken["series"][0]["hourly"][11] == 1 and taken["series"][0]["total"] == 1
    assert taken["series"][1]["hourly"][13] == 1 and taken["all"]["total"] == 2


def test_public_notes_count_as_replies():
    conn = db.connect(":memory:")
    db.replace_conversations(conn, 1, [conv(1, 7, "2026-12-15T08:00:00Z", source=2),
                                       conv(2, 7, "2026-12-16T08:00:00Z", source=2)], ROME, None)
    day = date(2026, 12, 16)
    # the note of the day before was already a reply: today the ticket is a follow-up
    assert [len(db.metric_hourly_rows(conn, m, day)) for m in ("taken", "old", "replies")] == [0, 1, 1]
