"""Waiting customers: open tickets where the customer had the last word."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import db, main, workdays
from .conftest import logged_in

ANNA, BOT = 7, 99


def ago(hours):
    return (NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture()
def conn(settings):
    global NOW  # a single instant per test: if the second changes halfway, the times no longer match
    NOW = datetime.now(timezone.utc)
    c = db.connect(settings.db_path)
    db.upsert_agents(c, [{"id": ANNA, "name": "Anna"}])
    db.set_bots(c, [BOT])
    yield c
    c.close()


def add(conn, id, *messages, status=2, read=True, **kw):
    """messages: (who, hours ago) with who = 'c' customer, 'a' Anna, 'b' bot, 'n' note by Anna."""
    updated = ago(min([h for _, h in messages], default=100))
    db.upsert_tickets(conn, [{"id": id, "created_at": ago(100), "updated_at": updated, "responder_id": ANNA,
                              "status": status, "subject": f"Problem {id}", **kw}], main.settings.tz)
    if read:
        db.replace_conversations(conn, id, [
            {"id": id * 100 + i, "user_id": {"c": 500, "b": BOT}.get(who, ANNA), "created_at": ago(h),
             "private": who == "n", "source": 2 if who == "n" else 0, "incoming": who == "c"}
            for i, (who, h) in enumerate(messages)], main.settings.tz, updated)


def waiting():
    r = logged_in().get("/api/waiting")
    assert r.status_code == 200
    return r.json()


def test_only_tickets_where_the_customer_had_the_last_word(conn):
    add(conn, 1, ("a", 50), ("c", 30))
    add(conn, 2, ("c", 50), ("a", 30))                  # already answered, even though still Open
    add(conn, 3, ("a", 50), ("c", 30), status=3)        # Pending
    add(conn, 4, ("b", 99))                             # only the bot: no agent has replied
    add(conn, 5, source=db.SOURCE_OUTBOUND)             # opened by us: it is the customer's turn
    add(conn, 6, ("c", 20), source=db.SOURCE_OUTBOUND)
    add(conn, 7, ("c", 15), responder_id=BOT)           # the bot's: ignored
    add(conn, 8, ("a", 50), ("c", 12), responder_id=BOT)    # even if Anna had it before
    add(conn, 9, ("a", 50), ("c", 10), responder_id=None)
    w = waiting()
    assert w["answered_open"] == 2
    assert [t["id"] for t in w["tickets"]] == [4, 1, 6, 9]  # oldest first
    assert {t["id"]: t["never_answered"] for t in w["tickets"]} == {1: False, 4: True, 6: False, 9: False}
    assert w["tickets"][-1]["agent_name"] is None
    db.set_state(conn, "bot_agent_ids", None)           # no bot configured: 99 is an agent like the others
    assert {t["id"] for t in waiting()["tickets"]} == {1, 6, 7, 8, 9}


def test_reminders_do_not_reset_the_wait_and_a_note_does_not_end_it(conn):
    first = ago(40)
    add(conn, 1, ("a", 50), ("c", 40), ("n", 20), ("c", 10))
    [t] = waiting()["tickets"]
    assert t["waiting_since"] == first and t["reminders"] == 1
    assert t["last_note"]["agent_name"] == "Anna"
    add(conn, 2, ("n", 60), ("a", 50), ("c", 40))       # note from before the message: not relevant
    assert {t["id"]: t["last_note"] is None for t in waiting()["tickets"]} == {1: False, 2: True}


def test_unread_messages_are_shown_as_uncertain(conn):
    add(conn, 1, ("c", 50), ("a", 30))
    assert waiting()["tickets"] == []
    db.upsert_tickets(conn, [{"id": 1, "created_at": ago(100), "updated_at": ago(5), "responder_id": ANNA, "status": 2}],
                      main.settings.tz)
    [t] = waiting()["tickets"]
    assert t["uncertain"] and [r["id"] for r in db.tickets_needing_conversations(conn, 9)] == [1]
    add(conn, 2, read=False)                            # never read: an agent may have replied already
    add(conn, 3, ("a", 50), ("c", 30))
    add(conn, 4, ("a", 50), ("c", 30))
    db.upsert_tickets(conn, [{"id": 4, "created_at": ago(100), "updated_at": ago(5), "responder_id": ANNA, "status": 2}],
                      main.settings.tz)                 # there is a message, but maybe also a more recent reply
    found = {t["id"]: (t["uncertain"], t["waiting_since"]) for t in waiting()["tickets"]}
    assert found == {1: (True, ago(5)), 2: (True, ago(100)), 3: (False, ago(30)), 4: (True, ago(30))}


@pytest.mark.parametrize("kind, days", [("work", 1.25), ("closed", 0)])     # one of the two differs from the normal calendar
def test_wait_follows_the_calendar_exceptions(conn, kind, days):
    add(conn, 1, ("a", 50), ("c", 30))
    for i in range(3):
        db.set_override(conn, (NOW.astimezone(main.settings.tz) - timedelta(days=i)).date(), kind, None)
    assert waiting()["tickets"][0]["waiting_days"] == pytest.approx(days, abs=0.06)     # 0.06: daylight saving change


@pytest.mark.parametrize("due, fr_due, state", [(-5, 90, "overdue"), (20, 90, "soon"), (90, 95, "ok"), (90, -5, "overdue")])
def test_nearest_deadline(conn, due, fr_due, state):
    add(conn, 1, due_by=ago(-due), fr_due_by=ago(-fr_due))
    assert waiting()["tickets"][0]["due_state"] == state
    add(conn, 2, ("a", 50), ("c", 30), due_by=ago(-90), fr_due_by=ago(5))   # already answered: only the resolution deadline counts
    assert {t["id"]: t["due_state"] for t in waiting()["tickets"]}[2] == "ok"


def test_elapsed_workdays_skips_days_off_and_halves_half_days():
    tz = main.settings.tz
    weekend = dict.fromkeys((date(2026, 12, 12), date(2026, 12, 13)), "closed")
    at = lambda day, hour: datetime(2026, 12, day, hour, tzinfo=tz)
    # Friday 11 at 18:00 -> Monday 14 at 9:00: 6 hours on Friday and 9 on Monday
    assert workdays.elapsed_workdays(at(11, 18), at(14, 9), tz, weekend) == pytest.approx(15 / 24)
    assert workdays.elapsed_workdays(at(14, 9), at(16, 9), tz, {}) == pytest.approx(2)
    assert workdays.elapsed_workdays(at(14, 0), at(15, 0), tz, {at(14, 0).date(): "half"}) == pytest.approx(0.5)


def test_private_email_counts_only_if_the_customer_received_it(conn):
    """Ticket forwarded to a technician with the customer in copy: Freshdesk records the following emails as notes."""
    add(conn, 1, read=False)
    base = {"user_id": ANNA, "private": True, "source": 2, "incoming": False}
    customer, tech = "Mario <Mario@customer.example>", "tech@other.example"
    convs = [
        {**base, "id": 1, "created_at": ago(90), "private": False, "source": 0, "to_emails": [customer]},
        {**base, "id": 2, "created_at": ago(80), "source": db.SOURCE_FORWARD, "to_emails": [tech], "cc_emails": ["mario@customer.example"]},
        {**base, "id": 3, "created_at": ago(70), "user_id": 500, "incoming": True, "from_email": tech},
        {**base, "id": 4, "created_at": ago(60), "to_emails": [tech], "cc_emails": ["mario@customer.example"]},
        {**base, "id": 5, "created_at": ago(50), "user_id": 500, "incoming": True, "from_email": tech},
        {**base, "id": 6, "created_at": ago(40), "to_emails": [tech]},                  # the customer did not receive it
        {**base, "id": 7, "created_at": ago(30), "to_emails": [], "cc_emails": None},   # internal note
    ]
    db.replace_conversations(conn, 1, convs, main.settings.tz, ago(100))
    [t] = waiting()["tickets"]
    assert t["waiting_since"] == ago(50) and t["reminders"] == 0 and t["last_note"]["at"] == ago(30)


def test_wait_restarts_from_the_message_that_reopened_the_ticket(conn):
    opened = lambda h: {"stats": {"status_updated_at": ago(h)}}
    add(conn, 1, ("b", 99), ("c", 10), ("c", 5), **opened(9.99))    # never answered by an agent, then pending
    add(conn, 2, ("a", 90), ("c", 80), ("c", 10), **opened(9.99))
    add(conn, 3, ("a", 90), ("c", 80), ("c", 10), **opened(100))    # always open: it is a reminder
    add(conn, 4, ("a", 90), ("c", 80), **opened(10))                # reopened by hand, without a new message
    add(conn, 5, **opened(100))
    found = {t["id"]: (t["waiting_since"], t["reminders"], t["never_answered"]) for t in waiting()["tickets"]}
    assert found == {1: (ago(10), 1, False), 2: (ago(10), 0, False), 3: (ago(80), 1, False),
                     4: (ago(80), 0, False), 5: (ago(100), 0, True)}
