from concurrent.futures import ThreadPoolExecutor
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from app import db

ROME = ZoneInfo("Europe/Rome")


def t(id, created, responder=None, updated="2026-12-16T12:00:00Z"):
    return {"id": id, "created_at": created, "updated_at": updated, "responder_id": responder,
            "status": 2, "priority": 1, "source": 1}


def test_local_date_and_hour_across_midnight():
    conn = db.connect(":memory:")
    # 23:30 UTC on 15/12 = 00:30 on 16/12 in Rome
    db.upsert_tickets(conn, [t(1, "2026-12-15T23:30:00Z", 10)], ROME)
    assert db.hourly_rows(conn, date(2026, 12, 16)) == [{"hour": 0, "responder_id": 10, "n": 1}]


def test_agents_and_placeholders():
    conn = db.connect(":memory:")
    db.upsert_agents(conn, [{"id": 1, "contact": {"name": "Anna", "email": "a@x", "active": True}}])
    db.upsert_tickets(conn, [t(1, "2026-12-16T08:00:00Z", 1), t(2, "2026-12-16T08:00:00Z", 7),
                             {**t(3, "2026-12-16T08:00:00Z", 1), "status": 3}, {**t(4, "2026-12-16T08:00:00Z", 1), "status": 5}], ROME)
    db.upsert_tickets(conn, [t(5, "2026-12-16T08:00:00Z", 99)], ROME)
    db.ensure_placeholder_agents(conn)
    assert db.placeholder_agent_ids(conn) == [7, 99]
    db.set_bots(conn, [99])
    assert db.placeholder_agent_ids(conn) == [7]
    agents = {a["id"]: a for a in db.list_agents(conn)}
    assert agents[1]["name"] == "Anna" and agents[1]["open_tickets"] == 1  # pending and closed excluded
    assert agents[7]["name"] == "Agent 7"


def test_complete_since_keeps_earliest_day():
    from app.sync import mark_complete_since
    conn = db.connect(":memory:")
    assert db.complete_since(conn) is None
    mark_complete_since(conn, date(2026, 12, 16))
    mark_complete_since(conn, date(2026, 11, 1))     # backfill further back
    mark_complete_since(conn, date(2026, 12, 20))    # must not move it forward
    assert db.complete_since(conn) == "2026-11-01"


def test_stale_data_never_overwrites_newer():
    conn = db.connect(":memory:")
    new = {**t(1, "2026-12-14T09:00:00Z", updated="2026-12-16T11:00:00Z"), "status": 4}
    db.upsert_tickets(conn, [new], ROME)
    # the search, with its index lagging behind, still returns the old status
    db.upsert_tickets(conn, [t(1, "2026-12-14T09:00:00Z", updated="2026-12-16T10:00:00Z")], ROME)
    assert conn.execute("SELECT status FROM tickets").fetchone()[0] == 4


def test_a_transaction_is_saved_whole_or_not_at_all(tmp_path):
    conn, other = db.connect(tmp_path / "t.db"), db.connect(tmp_path / "t.db")
    with pytest.raises(RuntimeError), db.transaction(conn):
        db.set_state(conn, "a", "1")
        with db.transaction(conn):      # part of the outer one: it is not saved on its own
            db.set_state(conn, "b", "1")
        assert db.get_state(other, "b") is None
        raise RuntimeError
    assert db.get_state(conn, "a") is db.get_state(conn, "b") is None
    db.set_state(other, "a", "2")       # nobody is left waiting


def test_new_database_can_be_opened_by_two_connections_at_once(tmp_path):
    """For example the server and an import started by hand. It is a race: 30 tries, because a single one often succeeds anyway."""
    with ThreadPoolExecutor(2) as pool:
        for i in range(30):
            for conn in pool.map(db.connect, [tmp_path / f"{i}.db"] * 2):
                assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
                conn.close()
