"""Working calendar: exceptions saved ONLY in the local DB, averages per working day."""
import pytest

from app import db

DEL = {"x-requested-with": "support-tide"}

pytestmark = pytest.mark.usefixtures("no_network")


@pytest.fixture()
def client(client, settings):
    conn = db.connect(settings.db_path)
    tz = settings.tz
    db.upsert_agents(conn, [{"id": 1, "contact": {"name": "Anna"}}])
    # week Mon 14 - Sun 20 December 2026: 4 tickets on weekdays + 1 on Saturday
    tickets = [("2026-12-14", 1), ("2026-12-15", 2), ("2026-12-16", 3), ("2026-12-17", 4), ("2026-12-19", 5)]
    db.upsert_tickets(conn, [{"id": i, "created_at": f"{d}T10:00:00Z", "responder_id": 1,
                              "updated_at": f"{d}T10:00:00Z"} for d, i in tickets], tz)
    for d, i in tickets:  # one public reply by Anna per ticket, on the same day
        db.replace_conversations(conn, i, [{"id": 100 + i, "user_id": 1, "created_at": f"{d}T11:00:00Z",
                                            "private": False, "source": 0, "incoming": False}],
                                 tz, f"{d}T10:00:00Z")
    conn.close()
    return client


WEEK = "from=2026-12-14&to=2026-12-20"


def test_average_uses_workdays_and_keeps_weekend_tickets(client):
    g = client.get(f"/api/global?{WEEK}").json()
    assert g["days"] == 7 and g["workdays"] == 5
    assert g["all"]["total"] == 5 and g["daily_avg"] == 1.0   # 5 tickets / 5 working days
    assert g["created"]["daily_avg"] == 1.0
    g = client.get("/api/global?from=2026-12-19&to=2026-12-20").json()      # no working days: no average
    assert g["workdays"] == 0 and g["daily_avg"] is None and g["all"]["total"] == 1


def test_average_counts_only_verified_days(client, settings):
    def averages(since, period=WEEK):
        with db.connect(settings.db_path) as conn:
            db.set_state(conn, "complete_since", since)
        g, w = (client.get(f"/api/{path}?{period}").json() for path in ("global", "work"))
        assert g["all"]["total"] == w["total"]["worked"]        # totals still cover the whole period
        return g["daily_avg"], g["created"]["daily_avg"], w["average"]
    # verified since Wednesday 16: the tickets of Wed, Thu and Sat remain, over 3 working days
    assert averages("2026-12-16") == (1.0, 1.0, {"from": "2026-12-16", "workdays": 3, "worked": {"1": 3}})
    assert averages("2026-12-18") == (1.0, 1.0, {"from": "2026-12-18", "workdays": 1, "worked": {"1": 1}})
    # the whole period is verified, or no day is: all of it is used
    for since in ("2026-12-01", "2026-12-21"):
        assert averages(since) == (1.0, 1.0, {"from": "2026-12-14", "workdays": 5, "worked": {"1": 5}})
    # only the weekend is verified: no average
    assert averages("2026-12-19") == (None, None, {"from": "2026-12-19", "workdays": 0, "worked": {"1": 1}})


def test_override_changes_average(client):
    assert client.put("/api/calendar/2026-12-19", json={"kind": "work", "note": " Trade fair "}).status_code == 200
    assert client.put("/api/calendar/2026-12-14", json={"kind": "closed"}).status_code == 200
    g = client.get(f"/api/global?{WEEK}").json()
    assert g["workdays"] == 5 and g["daily_avg"] == 1.0
    assert client.put("/api/calendar/2026-12-15", json={"kind": "closed"}).status_code == 200
    g = client.get(f"/api/global?{WEEK}").json()
    assert g["workdays"] == 4 and g["daily_avg"] == 1.25

    cal = client.get("/api/calendar?year=2026").json()
    day = {d["day"]: d for d in cal["days"]}
    assert day["2026-12-19"] == {"day": "2026-12-19", "workday": True, "weight": 1, "reason": "rest_day",
                                 "override": "work", "note": "Trade fair"}
    assert day["2026-12-25"]["workday"] is False and day["2026-12-25"]["reason"] == "christmas"
    assert cal["workdays_by_month"][11] == 21 + 1 - 2

    assert client.delete("/api/calendar/2026-12-19", headers=DEL).status_code == 204
    assert client.delete("/api/calendar/2026-12-19", headers=DEL).status_code == 204  # idempotent
    assert client.get("/api/calendar?year=2026").json()["workdays_by_month"][11] == 21 - 2


def test_holidays_and_working_days_are_chosen_in_the_settings(client):
    def reasons(*days):
        cal = client.get("/api/calendar?year=2026").json()
        return cal["holidays"], *({d["day"]: d for d in cal["days"]}[f"2026-{day}"]["reason"] for day in days)
    average = lambda: [client.get(f"/api/global?{WEEK}").json()[k] for k in ("workdays", "daily_avg")]
    assert client.put("/api/settings", json={"HOLIDAYS": "us"}).json()["values"]["HOLIDAYS"] == "us"
    assert reasons("07-03", "12-08") == ("us", "moved_holiday", None)       # past days too
    for empty in ("none", "custom"):
        client.put("/api/settings", json={"HOLIDAYS": empty})
        assert reasons("12-25", "12-19") == (empty, None, "rest_day") and average() == [5, 1.0]
    # from Sunday to Wednesday: Thursday 17 and Saturday 19 are days off, Sunday 20 is not
    assert client.put("/api/settings", json={"WORKDAYS": ["sun", "mon", "tue", "wed"]}).json()["values"]["WORKDAYS"] == ["mon", "tue", "wed", "sun"]
    assert reasons("12-17", "12-20") == ("custom", "rest_day", None) and average() == [4, 1.25]
    assert client.put("/api/calendar/2026-12-17", json={"kind": "work"}).json()["reason"] == "rest_day"
    assert average() == [5, 1.0]        # the exception wins
    client.put("/api/settings", json={"WORKDAYS": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]})
    assert average() == [7, 0.71]


def test_validation(client):
    assert client.put("/api/calendar/2026-12-19", json={"kind": "nope"}).status_code == 422
    assert client.put("/api/calendar/2026-13-40", json={"kind": "work"}).status_code == 400
    assert client.put("/api/calendar/2026-12-19", json={"kind": "work", "note": "x" * 81}).status_code == 422
    assert client.get("/api/calendar?year=1900").status_code == 400


def test_half_day_counts_half_even_when_set_later(client):
    assert client.put("/api/calendar/2026-12-17", json={"kind": "half", "note": "morning"}).status_code == 200
    g = client.get(f"/api/global?{WEEK}").json()
    assert g["workdays"] == 4.5 and g["daily_avg"] == round(5 / 4.5, 2)
    cal = client.get("/api/calendar?year=2026").json()
    day = {d["day"]: d for d in cal["days"]}["2026-12-17"]
    assert (day["workday"], day["weight"], day["override"]) == (True, 0.5, "half")
    assert cal["workdays_by_month"][11] == 20.5
    # also a Saturday worked only in the morning
    assert client.put("/api/calendar/2026-12-19", json={"kind": "half"}).status_code == 200
    assert client.get(f"/api/global?{WEEK}").json()["workdays"] == 5
