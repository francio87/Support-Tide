"""Work of the agents: first touch and follow-ups, handovers between colleagues, bot, typical day."""
import dataclasses
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import db, main, stats
from .conftest import logged_in

ROME = ZoneInfo("Europe/Rome")
ANNA, LUCA, BOT = 7, 8, 99
SAT, MON, TUE = "2026-12-12", "2026-12-14", "2026-12-15"


def msg(id, user, when, private=False, incoming=False):
    return {"id": id, "user_id": user, "created_at": when, "private": private,
            "source": 2 if private else 0, "incoming": incoming}


def ticket(id, created, responder=ANNA, updated="2026-12-15T20:00:00Z", **kw):
    return {"id": id, "created_at": created, "updated_at": updated, "responder_id": responder,
            "status": 3, "subject": f"Problem {id}", **kw}


@pytest.fixture()
def conn(settings, monkeypatch):
    s = dataclasses.replace(settings, ticket_base_url="https://help.example.it")
    monkeypatch.setattr(main, "settings", s)
    c = db.connect(s.db_path)
    db.upsert_agents(c, [{"id": ANNA, "name": "Anna"}, {"id": LUCA, "name": "Luca"}, {"id": BOT, "name": "Robot"}])
    db.set_bots(c, [BOT])
    db.set_state(c, "complete_since", "2026-10-01")
    db.set_state(c, "assignments_since", "2026-12-20T00:00:00Z")
    yield c
    c.close()


@pytest.fixture()
def api(conn, client):
    def get(path, **params):
        r = client.get(f"/api/{path}", params={k.rstrip("_"): v for k, v in params.items()})
        assert r.status_code == 200, r.text
        return r.json()
    return get


def add(conn, t, *messages):
    db.upsert_tickets(conn, [t], ROME)
    db.replace_conversations(conn, t["id"], list(messages), ROME, t["updated_at"])


def by_agent(work):
    return {a["name"]: a for a in work["agents"]}


def test_saturday_ticket_answered_on_monday_is_new_on_monday(conn, api):
    add(conn, ticket(1, f"{SAT}T23:30:00Z"), msg(1, ANNA, f"{MON}T09:00:00Z"), msg(2, ANNA, f"{MON}T15:00:00Z"),
        msg(3, ANNA, f"{TUE}T09:00:00Z"))
    monday = by_agent(api("work", from_=MON, to=MON))["Anna"]
    assert (monday["new"], monday["old"], monday["worked"], monday["replies"]) == (1, 0, 1, 2)
    tuesday = by_agent(api("work", from_=TUE, to=TUE))["Anna"]
    assert (tuesday["new"], tuesday["old"], tuesday["worked"]) == (0, 1, 1)
    # replied twice on Monday: at 16 it does not become a follow-up
    assert api("today", date=MON)["old"]["total"] == 0
    [t] = api("work/tickets", agent=ANNA, from_=MON, to=MON)["tickets"]
    assert t["kind"] == "new" and t["age_days"] == 1 and t["url"] == "https://help.example.it/a/tickets/1"


def test_midnight_splits_days_in_local_time(conn, api):
    add(conn, ticket(1, f"{MON}T10:00:00Z"), msg(1, ANNA, f"{MON}T22:59:00Z"), msg(2, ANNA, f"{MON}T23:01:00Z"))
    assert by_agent(api("work", from_=MON, to=MON))["Anna"]["new"] == 1
    assert by_agent(api("work", from_=TUE, to=TUE))["Anna"]["old"] == 1


@pytest.mark.parametrize("before", [f"{MON}T08:00:00Z", f"{SAT}T08:00:00Z"])  # same day and day before
def test_bot_is_never_an_operator_nor_a_colleague(conn, api, before):
    add(conn, ticket(1, f"{SAT}T07:00:00Z"), msg(1, BOT, before), msg(2, ANNA, f"{MON}T09:00:00Z"))
    w = api("work", from_=SAT, to=MON)
    assert list(by_agent(w)) == ["Anna"]
    assert w["total"]["worked"] == w["total"]["new"] == 1 and w["total"]["from_colleague"] == w["total"]["support"] == 0
    assert [a["name"] for a in api("agents")] == ["Anna", "Luca"]
    assert api("global", from_=SAT, to=MON)["all"]["total"] == 1


@pytest.mark.parametrize("first, responder, tag", [
    (f"{SAT}T08:00:00Z", LUCA, "from_colleague"), (f"{SAT}T08:00:00Z", ANNA, "support"),
    (f"{SAT}T08:00:00Z", None, "support"),
    (f"{MON}T08:00:00Z", LUCA, "from_colleague"),       # on the same day too
])
def test_ticket_answered_by_a_colleague_before(conn, api, first, responder, tag):
    add(conn, ticket(1, f"{SAT}T07:00:00Z", responder), msg(3, 9, f"{SAT}T07:30:00Z"),      # the last colleague counts
        msg(1, ANNA, first), msg(2, LUCA, f"{MON}T09:00:00Z"))
    luca = by_agent(api("work", from_=MON, to=MON))["Luca"]
    assert luca["new"] == 1 and luca[tag] == 1 and luca["from_colleague"] + luca["support"] == 1
    assert luca["colleagues"][0]["name"] == "Anna"
    [t] = api("work/tickets", agent=LUCA, from_=MON, to=MON)["tickets"]
    assert (t["tag"], t["colleague_name"]) == (tag, "Anna")


def test_private_note_is_not_support(conn, api):
    add(conn, ticket(1, f"{SAT}T07:00:00Z", LUCA), msg(1, ANNA, f"{SAT}T08:00:00Z", private=True),
        msg(2, LUCA, f"{MON}T09:00:00Z"))
    w = by_agent(api("work", from_=SAT, to=MON))
    assert list(w) == ["Luca"] and w["Luca"]["from_colleague"] == 0
    assert api("handovers", from_=SAT, to=MON)["tickets"] == []


def test_reopened_only_if_customer_wrote_after_last_reply(conn, api):
    add(conn, ticket(1, f"{SAT}T07:00:00Z"), msg(1, ANNA, f"{MON}T09:00:00Z"),
        msg(2, 500, f"{MON}T18:00:00Z", incoming=True), msg(3, ANNA, f"{TUE}T09:00:00Z"))
    add(conn, ticket(2, f"{SAT}T07:00:00Z"), msg(4, 500, f"{SAT}T09:00:00Z", incoming=True),
        msg(5, ANNA, f"{MON}T09:00:00Z"), msg(6, ANNA, f"{TUE}T09:30:00Z"))      # reminder from the agent
    anna = by_agent(api("work", from_=TUE, to=TUE))["Anna"]
    assert anna["old"] == 2 and anna["reopened"] == 1
    assert anna["replies"] == 2, "customer messages are not replies"
    assert db.conversations_count(conn) == 4


def test_totals_match_the_metrics_of_the_charts(conn, api):
    add(conn, ticket(1, f"{SAT}T07:00:00Z", LUCA), msg(1, ANNA, f"{SAT}T08:00:00Z"), msg(2, LUCA, f"{MON}T09:00:00Z"),
        msg(3, ANNA, f"{MON}T10:00:00Z"), msg(4, LUCA, f"{TUE}T09:00:00Z"), msg(5, LUCA, f"{TUE}T10:00:00Z"))
    for g in ("day", "week", "month"):
        w = api("work", from_=SAT, to=TUE, granularity=g)
        for key, metric in {"new": "taken", "old": "old", "worked": "worked", "replies": "replies"}.items():
            chart = api("global", from_=SAT, to=TUE, granularity=g, metric=metric)
            assert w["total"][key] == chart["all"]["total"]
            assert sum(map(sum, api("heatmap", from_=SAT, to=TUE, metric=metric)["values"])) >= w["total"][key]
            if key != "worked":
                assert w["total"]["by_period"][key] == chart["all"]["values"]
        assert w["total"]["new"] + w["total"]["old"] == w["total"]["worked"]
    assert "Luca" in logged_in().get(f"/api/export.csv?from={SAT}&to={TUE}&metric=old").text


def test_typical_day_is_known_even_without_work_in_the_period(conn, api):
    for i, day in enumerate(("14", "15", "16", "17", "18"), 1):
        add(conn, ticket(i, f"2026-12-{day}T08:00:00Z"), msg(i, ANNA, f"2026-12-{day}T09:00:00Z"))
    w = api("work", from_="2026-12-21", to="2026-12-21")
    assert w["agents"] == [] and w["typical"] == {str(ANNA): 1}
    # together: Luca is there for 3 days only and has no typical day alone, but he counts in the total
    for i, day in enumerate(("14", "15", "16"), 6):
        add(conn, ticket(i, "2026-12-14T08:00:00Z", LUCA), msg(i, LUCA, f"2026-12-{day}T09:00:00Z"))
    together = lambda **kw: api("today", date="2026-12-21", **kw)["typical"]
    assert together() == {"worked": 2, "created": 1}            # 2 2 2 1 1 worked, 4 1 1 1 1 created
    assert together(agents=ANNA) == {"worked": 1, "created": None}
    assert together(agents=LUCA) == {"worked": None, "created": None}
    typical = lambda: api("work", from_="2026-12-21", to="2026-12-21")["typical"]
    db.set_override(conn, date(2026, 12, 16), "half", None)     # 4 full days left: not enough
    assert typical() == {}
    db.delete_override(conn, date(2026, 12, 16))
    db.set_state(conn, "complete_since", "2026-12-15")          # and this way 4 verified days
    assert typical() == {}


def test_heatmap_by_weekday_and_agent(conn, api):
    add(conn, ticket(1, f"{MON}T08:00:00Z"), msg(1, ANNA, f"{MON}T09:00:00Z"), msg(2, LUCA, f"{TUE}T14:00:00Z"))
    h = api("heatmap", from_=SAT, to=TUE, agents=ANNA)
    assert h["values"][0][10] == 1 and sum(map(sum, h["values"])) == 1
    assert h["weekday_days"] == [1, 1, 0, 0, 0, 1, 1]
    assert h["average"] == {k: h[k] for k in ("weekday_days", "values")}
    db.set_state(conn, "complete_since", TUE)               # only Tuesday is verified: the averages count from there
    h = api("heatmap", from_=SAT, to=TUE)
    assert sum(map(sum, h["values"])) == 2 and h["weekday_days"] == [1, 1, 0, 0, 0, 1, 1]
    assert sum(map(sum, h["average"]["values"])) == h["average"]["values"][1][15] == 1
    assert h["average"]["weekday_days"] == [0, 1, 0, 0, 0, 0, 0]
    assert api("heatmap", from_=SAT, to=TUE, metric="created", agents="")["values"][0][9] == 1


def test_typical_day_ignores_absences_half_days_and_incomplete_data():
    days = [(date(2026, 11, 2) + timedelta(days=i)).isoformat() for i in range(6)]
    rows = [{"day": d, "responder_id": ANNA, "n": n} for d, n in zip(days, (2, 4, 6, 8, 100, 10))]
    rows.append({"day": days[0], "responder_id": LUCA, "n": 3})
    full = set(days) - {days[4]}                        # half day: left out
    assert stats.typical_days(rows, full) == {ANNA: 6}  # Luca has a single day: not meaningful
    long = [{"day": f"2026-{m:02d}-{d:02d}", "responder_id": ANNA, "n": 1 if m == 9 else 5}
            for m in (9, 10) for d in range(1, 21)]
    assert stats.typical_days(long, {r["day"] for r in long}) == {ANNA: 5}  # only the last 20


def test_half_day_halves_the_reference(conn, api):
    client = logged_in()
    assert client.put(f"/api/calendar/{MON}", json={"kind": "half", "note": "closed in the afternoon"}).status_code == 200
    w = api("work", from_=MON, to=TUE)
    assert w["workdays"] == 1.5


def test_long_tickets_count_every_day_since_they_exist(conn, api):
    at = lambda id, user, day: msg(id, user, f"2026-12-{day}T09:00:00Z")
    # 5 different days: on the 14th two agents work on it. What happens after the period does not count
    add(conn, ticket(1, "2026-12-09T08:00:00Z"), at(1, ANNA, "09"), at(2, ANNA, "10"), at(3, ANNA, "11"), at(4, ANNA, "14"),
        at(5, LUCA, "14"), at(6, LUCA, "15"), at(7, BOT, "16"), at(8, ANNA, "17"))
    add(conn, ticket(2, "2026-12-09T08:00:00Z"), *[at(10 + i, u, d) for i, (u, d) in enumerate(  # the bot does not make it longer
        [(ANNA, "09"), (ANNA, "10"), (ANNA, "11"), (ANNA, "14"), (BOT, "15")])])
    long = lambda from_, to, **kw: [(t["ticket_id"], t["days"], [(a["name"], a["days"]) for a in t["agents"]])
                                    for t in api("work/long", from_=from_, to=to, **kw)["tickets"]]
    assert long(TUE, TUE) == [(1, 5, [("Anna", 4), ("Luca", 2)])]
    assert long(MON, MON) == []                             # up to Monday there were 4
    assert long("2026-12-16", "2026-12-16") == []           # only the bot wrote that day
    assert long(TUE, TUE, agents=ANNA) == []                # only Luca worked on it on Tuesday
    assert long(TUE, TUE, agents=f"{ANNA},{LUCA}") == long(TUE, TUE)


def test_handovers_recorded_once_and_never_from_stale_data(conn, api):
    t = lambda responder, hour: ticket(1, f"{SAT}T07:00:00Z", responder, updated=f"2026-12-21T{hour}:00:00Z")
    db.upsert_tickets(conn, [t(ANNA, 10)], ROME)
    db.upsert_tickets(conn, [t(LUCA, 12)], ROME)
    db.upsert_tickets(conn, [t(LUCA, 12)], ROME)      # same data read again
    db.upsert_tickets(conn, [t(ANNA, 11)], ROME)      # search index lagging behind
    h = api("handovers", from_="2026-12-21", to="2026-12-21")
    assert [(x["from_name"], x["to_name"], x["estimated"]) for x in h["tickets"]] == [("Anna", "Luca", False)]
    assert h["receivers"] == [{"agent_id": LUCA, "name": "Luca", "total": 1,
                               "from": [{"agent_id": ANNA, "name": "Anna", "n": 1}]}]


def test_handover_through_a_group_and_first_assignment(conn, api):
    t = lambda id, responder, hour: ticket(id, f"{SAT}T07:00:00Z", responder, updated=f"2026-12-21T{hour}:00:00Z")
    for hour, responder in ((10, ANNA), (11, None), (12, LUCA)):    # escalated to a group, then taken
        db.upsert_tickets(conn, [t(1, responder, hour)], ROME)
    for hour, responder in ((10, None), (11, LUCA)):                # first assignment: not a handover
        db.upsert_tickets(conn, [t(2, responder, hour)], ROME)
    for hour, responder in ((10, ANNA), (11, None), (12, ANNA)):    # back to the same agent
        db.upsert_tickets(conn, [t(3, responder, hour)], ROME)
    for hour, responder in ((10, BOT), (11, LUCA)):                 # the bot is not a colleague
        db.upsert_tickets(conn, [t(4, responder, hour)], ROME)
    for hour, responder in ((10, ANNA), (11, BOT)):                 # not even when it receives the ticket
        db.upsert_tickets(conn, [t(5, responder, hour)], ROME)
    for hour, responder in ((10, ANNA), (11, BOT), (12, LUCA)):     # but whoever takes it from the bot receives it from Anna
        db.upsert_tickets(conn, [t(6, responder, hour)], ROME)
    for hour, responder in ((10, ANNA), (11, None), (12, BOT), (13, None), (14, BOT), (15, LUCA)):
        db.upsert_tickets(conn, [t(7, responder, hour)], ROME)
    for hour, responder in ((10, LUCA), (11, ANNA), (12, BOT), (13, ANNA)):     # back to Anna: only Luca -> Anna
        db.upsert_tickets(conn, [t(8, responder, hour)], ROME)
    h = api("handovers", from_="2026-12-21", to="2026-12-21")
    assert sorted((x["ticket_id"], x["from_name"], x["to_name"]) for x in h["tickets"]) == [
        (1, "Anna", "Luca"), (6, "Anna", "Luca"), (7, "Anna", "Luca"), (8, "Luca", "Anna")]
    assert api("handovers", from_="2026-12-22", to="2026-12-23")["tickets"] == []


def test_handovers_before_recording_are_estimated(conn, api):
    add(conn, ticket(1, f"{SAT}T07:00:00Z", LUCA), msg(1, ANNA, f"{SAT}T08:00:00Z"), msg(2, LUCA, f"{MON}T09:00:00Z"))
    [x] = api("handovers", from_=SAT, to=TUE)["tickets"]
    assert x["estimated"] and (x["day"], x["from_name"], x["to_name"]) == (MON, "Anna", "Luca")
    # after recording started only the recorded changes count
    add(conn, ticket(2, f"{SAT}T07:00:00Z", LUCA), msg(3, ANNA, f"{SAT}T08:00:00Z"), msg(4, LUCA, "2026-12-21T09:00:00Z"))
    assert api("handovers", from_="2026-12-21", to="2026-12-21")["tickets"] == []
    # a handover already recorded is not estimated again
    db.set_state(conn, "assignments_since", f"{MON}T00:00:00Z")
    add(conn, ticket(3, f"{SAT}T07:00:00Z", ANNA, updated=f"{MON}T08:00:00Z"), msg(5, ANNA, f"{SAT}T08:00:00Z"))
    add(conn, ticket(3, f"{SAT}T07:00:00Z", LUCA, updated=f"{MON}T09:00:00Z"), msg(5, ANNA, f"{SAT}T08:00:00Z"),
        msg(6, LUCA, f"{MON}T09:00:00Z"))
    assert [(x["ticket_id"], x["estimated"]) for x in api("handovers", from_=MON, to=MON)["tickets"]
            if x["ticket_id"] == 3] == [(3, False)]


def test_agents_limit_every_total_and_add_up_to_the_team(conn, api):
    add(conn, ticket(1, "2026-12-14T08:00:00Z"), msg(1, ANNA, "2026-12-14T09:00:00Z"))
    add(conn, ticket(2, "2026-12-14T08:00:00Z", LUCA), msg(2, LUCA, "2026-12-14T09:00:00Z"), msg(3, LUCA, "2026-12-14T10:00:00Z"))
    add(conn, ticket(3, "2026-12-14T08:00:00Z", None))
    add(conn, ticket(4, "2026-12-14T08:00:00Z", BOT), msg(4, BOT, "2026-12-14T08:01:00Z"))      # the bot's: ignored
    add(conn, ticket(5, "2026-12-14T08:00:00Z", BOT), msg(5, ANNA, "2026-12-14T09:00:00Z"))     # Anna handed it to the bot
    client, day = logged_in(), "2026-12-14"

    def totals(agents):
        w = client.get(f"/api/work?from={day}&to={day}{agents}").json()
        g = client.get(f"/api/global?from={day}&to={day}&metric=replies{agents}").json()
        t = client.get(f"/api/today?date={day}{agents}").json()
        h = client.get(f"/api/heatmap?from={day}&to={day}&metric=created{agents}").json()
        csv = client.get(f"/api/export.csv?from={day}&to={day}&metric=replies{agents}").text.splitlines()[-1]
        assert csv.split(";")[-3:] == [str(g[k]["total"]) for k in ("all", "created", "unassigned")]
        assert sum(map(sum, h["values"])) == g["created"]["total"]
        return [w["total"]["worked"], g["all"]["total"], g["created"]["total"], g["unassigned"]["total"],
                t["taken"]["total"] + t["old"]["total"], t["created"]["total"], t["unassigned"]["total"]]

    assert totals("") == [3, 4, 4, 1, 3, 4, 1]
    assert totals(f"&agents={ANNA}") == [2, 2, 1, 0, 2, 1, 0]
    assert totals(f"&agents={LUCA}") == [1, 2, 1, 0, 1, 1, 0]
    assert totals(f"&agents={ANNA},{LUCA}") == [3, 4, 2, 0, 3, 2, 0]


def numbers(api, day):
    """(new, old, worked, replies) of Anna; the charts and the agent page must agree."""
    w = by_agent(api("work", from_=day, to=day)).get("Anna", {"new": 0, "old": 0, "worked": 0, "replies": 0})
    found = tuple(w[k] for k in ("new", "old", "worked", "replies"))
    assert found == tuple(api("global", metric=m, agents=ANNA, from_=day, to=day)["all"]["total"] for m in ("taken", "old", "worked", "replies"))
    hours = api("today", date=day, agents=ANNA)
    assert found[:2] == (hours["taken"]["total"], hours["old"]["total"]) and hours["series"] == [{"agent_id": ANNA, **hours["taken"]}]
    assert found[2] == sum(map(sum, api("heatmap", from_=day, to=day, metric="worked", agents=ANNA)["values"]))
    return found


def test_evaluating_the_bot_answer_is_work(conn, api):
    bot = msg(1, BOT, f"{SAT}T09:00:30Z")
    add(conn, ticket(1, f"{SAT}T09:00:00Z", None, status=2, updated=f"{SAT}T09:00:30Z"), bot)
    assert numbers(api, SAT) == (0, 0, 0, 0)
    # on Monday Anna takes it: the reply is fine and she sets it to pending; then it closes by itself
    add(conn, ticket(1, f"{SAT}T09:00:00Z", status=3, updated=f"{MON}T10:00:00Z"), bot)
    add(conn, ticket(1, f"{SAT}T09:00:00Z", status=5, updated=f"{TUE}T03:00:00Z"), bot)
    assert numbers(api, MON) == (1, 0, 1, 0) and numbers(api, TUE) == (0, 0, 0, 0)
    [row] = api("work/tickets", agent=ANNA, from_=MON, to=MON)["tickets"]
    assert row["kind"] == "new" and row["replies"] == 0 and row["tag"] is None
    # the customer is not satisfied: Tuesday's reply is work on a ticket already seen
    add(conn, ticket(1, f"{SAT}T09:00:00Z", status=3, updated=f"{TUE}T10:00:00Z"), bot,
        msg(2, 500, f"{TUE}T09:00:00Z", incoming=True), msg(3, ANNA, f"{TUE}T10:00:00Z"))
    assert numbers(api, MON) == (1, 0, 1, 0) and numbers(api, TUE) == (0, 1, 1, 1)
    assert api("work/tickets", agent=ANNA, from_=TUE, to=TUE)["tickets"][0]["reopened"]


@pytest.mark.parametrize("messages, responder", [
    ([], ANNA),                                                                         # the bot did not reply
    ([msg(1, BOT, f"{MON}T08:01:00Z"), msg(2, LUCA, f"{MON}T09:00:00Z")], ANNA),         # a colleague has already replied
    ([msg(1, BOT, f"{MON}T08:01:00Z")], None),                                          # nobody took it
    ([msg(1, BOT, f"{MON}T08:01:00Z")], BOT),
])
def test_leaving_open_is_not_work_otherwise(conn, api, messages, responder):
    add(conn, ticket(1, f"{MON}T08:00:00Z", responder, status=2, updated=f"{MON}T08:00:00Z"))
    add(conn, ticket(1, f"{MON}T08:00:00Z", responder, status=3, updated=f"{MON}T10:00:00Z"), *messages)
    assert numbers(api, MON) == (0, 0, 0, 0)


def test_answering_and_pausing_counts_once(conn, api):
    add(conn, ticket(1, f"{MON}T08:00:00Z", status=2, updated=f"{MON}T08:00:00Z"))
    add(conn, ticket(1, f"{MON}T08:00:00Z", status=3, updated=f"{MON}T10:00:00Z"),
        msg(1, BOT, f"{MON}T08:01:00Z"), msg(2, ANNA, f"{MON}T10:00:02Z"))
    assert numbers(api, MON) == (1, 0, 1, 1)


def test_old_evaluations_are_asked_once_and_use_the_first_date(conn, api):
    add(conn, ticket(1, f"{SAT}T09:00:00Z", status=5), msg(1, BOT, f"{SAT}T09:00:30Z"))
    add(conn, ticket(2, f"{SAT}T09:00:00Z", status=5), msg(2, BOT, f"{SAT}T09:00:30Z"))
    add(conn, ticket(3, f"{SAT}T09:00:00Z", status=5), msg(3, ANNA, f"{SAT}T09:00:30Z"))
    assert sorted(r["id"] for r in db.tickets_without_dates(conn)) == [1, 2]
    db.upsert_tickets(conn, [ticket(1, f"{SAT}T09:00:00Z", status=5, stats={
        "pending_since": f"{MON}T10:00:00Z", "closed_at": f"{TUE}T03:00:00Z", "status_updated_at": f"{TUE}T03:00:00Z"})], ROME)
    db.mark_dates_missing(conn, 2)
    assert db.tickets_without_dates(conn) == [] and numbers(api, MON) == (1, 0, 1, 0)


def test_a_late_closure_is_not_an_evaluation(conn, api):
    closed = lambda day: {"status": 5, "stats": {"pending_since": None, "closed_at": f"{day}T10:00:00Z", "status_updated_at": f"{day}T10:00:00Z"}}
    add(conn, ticket(1, f"{SAT}T09:00:00Z", **closed(TUE)), msg(1, BOT, f"{SAT}T09:00:30Z"))    # closed in bulk days later
    add(conn, ticket(2, f"{TUE}T09:00:00Z", **closed(TUE)), msg(2, BOT, f"{TUE}T09:00:30Z"))    # closed at once
    assert numbers(api, TUE) == (1, 0, 1, 0)
    assert [tuple(r) for r in db.tickets_without_dates(conn)] == [(1, 1)]       # its dates are already here: they are not asked again
