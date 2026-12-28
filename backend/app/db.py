"""Local SQLite database: tickets and agents synced from Freshdesk."""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta, timezone
from email.utils import getaddresses
from pathlib import Path
from typing import Sequence
from zoneinfo import ZoneInfo

STATUS_OPEN = 2  # "Open / In progress": waiting for the agent to act
# Row by row, the tickets whose messages may have to be read: see NEEDS_CONVERSATIONS. Also the condition of an index.
TO_READ = f"""read_for IS NOT COALESCE(updated_at, 0)
    AND (agent_responded_at IS NULL OR status = {STATUS_OPEN} OR forwarded OR agent_responded_at > COALESCE(read_for, 0))"""

# Instants are seconds since 1970 (UTC); days are whole numbers too, days since 1970 in the configured time zone.
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS agents (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    email   TEXT,
    active  INTEGER NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY,
    created_at          INTEGER NOT NULL,
    created_day         INTEGER NOT NULL,
    created_hour        INTEGER NOT NULL CHECK (created_hour BETWEEN 0 AND 23),
    responder_id        INTEGER,         -- assigned agent (NULL = unassigned)
    status              INTEGER,         -- NULL = deleted or spam
    priority            INTEGER,
    source              INTEGER,
    updated_at          INTEGER,
    read_for            INTEGER,         -- updated_at for which the messages were read (NULL = to be read)
    due_by              INTEGER,         -- resolution due date
    fr_due_by           INTEGER,         -- first reply due date
    agent_responded_at  INTEGER,         -- last reply from an agent (NULL = unknown, 0 = never replied)
    status_since        INTEGER,         -- last status change (NULL = to be asked to Freshdesk, 0 = not available)
    forwarded           INTEGER NOT NULL DEFAULT 0,  -- 1 = forwarded by email: replies do not update agent_responded_at
    subject             TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS ix_tickets_created ON tickets(created_day, created_hour, responder_id);
CREATE INDEX IF NOT EXISTS ix_tickets_open ON tickets(responder_id) WHERE status = {STATUS_OPEN};
CREATE INDEX IF NOT EXISTS ix_tickets_to_read ON tickets(updated_at) WHERE {TO_READ};
-- the messages that matter: those the customer can read, private notes and the customer's own. Only when, never the text
CREATE TABLE IF NOT EXISTS messages (
    ticket_id   INTEGER NOT NULL,
    id          INTEGER NOT NULL,
    user_id     INTEGER,                 -- agent or bot (NULL = the customer)
    at          INTEGER NOT NULL,
    day         INTEGER,                 -- in the configured time zone (NULL for the customer)
    hour        INTEGER,
    kind        INTEGER NOT NULL CHECK (kind IN (0, 1, 2)),  -- see REPLY, NOTE and CUSTOMER
    PRIMARY KEY (ticket_id, id)
) STRICT, WITHOUT ROWID;
-- first time an assigned ticket left the Open status, and who had it (NULL = date not available)
CREATE TABLE IF NOT EXISTS first_handled (
    ticket_id   INTEGER PRIMARY KEY,
    user_id     INTEGER,
    at          INTEGER,
    day         INTEGER,
    hour        INTEGER
) STRICT;
-- the work of the agents, computed from the two tables above by _save_work: one row per day, agent, hour and ticket.
-- The last three columns are only in the first row of the day: `first_at IS NOT NULL` = one row per day, agent and ticket
CREATE TABLE IF NOT EXISTS work (
    day           INTEGER NOT NULL,
    user_id       INTEGER NOT NULL,
    hour          INTEGER NOT NULL,
    ticket_id     INTEGER NOT NULL,
    replies       INTEGER NOT NULL,      -- 0 = only approved the bot's reply
    is_new        INTEGER NOT NULL,      -- 1 = the first day that agent works on the ticket
    ticket_days   INTEGER NOT NULL,      -- days of work on the ticket so far, everyone together, this one included
    first_at      INTEGER,               -- when that agent started that day
    colleague_id  INTEGER,               -- if is_new: the last other agent who had already replied to the customer
    reopened      INTEGER,               -- if not is_new: 1 = the customer wrote after the last work on it
    PRIMARY KEY (day, user_id, hour, ticket_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_work_ticket ON work(ticket_id);
CREATE INDEX IF NOT EXISTS ix_work_colleague ON work(day, colleague_id) WHERE colleague_id IS NOT NULL;
-- changes of assignee seen during the sync (NULL = unassigned)
CREATE TABLE IF NOT EXISTS assignment_changes (
    id          INTEGER PRIMARY KEY,
    ticket_id   INTEGER NOT NULL,
    from_id     INTEGER,
    to_id       INTEGER,
    changed_at  INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS ix_assignment_ticket ON assignment_changes(ticket_id);
-- groups of agents created by the user (local data, never sent to Freshdesk)
CREATE TABLE IF NOT EXISTS agent_groups (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    agent_ids   TEXT NOT NULL,           -- JSON: [id, ...]
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (
    key   TEXT PRIMARY KEY,
    value TEXT
);
-- exceptions to the working calendar chosen by the user (local data)
CREATE TABLE IF NOT EXISTS calendar_overrides (
    day         TEXT PRIMARY KEY,        -- YYYY-MM-DD
    kind        TEXT NOT NULL CHECK (kind IN ('work', 'half', 'closed')),
    note        TEXT,
    updated_at  TEXT NOT NULL
);
-- who can sign in to the dashboard: they are not the Freshdesk agents
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,  -- a deleted id is never reused
    name          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password      TEXT NOT NULL,           -- salted hash, see auth.py
    admin         INTEGER NOT NULL,
    must_change   INTEGER NOT NULL,        -- temporary password, to be changed at the first sign-in
    created_at    TEXT NOT NULL,
    last_login_at TEXT
);
-- interface language chosen by the user (no row = the default one)
CREATE TABLE IF NOT EXISTS user_language (
    user_id   INTEGER PRIMARY KEY,
    language  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,          -- SHA-256: whoever reads the database cannot use the sessions
    user_id     INTEGER NOT NULL,
    expires_at  TEXT NOT NULL              -- expired ones stay for a while: they tell which browsers the user has already signed in from
);
-- 2FA. The key is not here: it is derived from `seed` and from a secret outside the database, see auth.py
CREATE TABLE IF NOT EXISTS totp (
    user_id    INTEGER PRIMARY KEY,
    seed       TEXT NOT NULL,
    last_step  INTEGER                     -- last code used, no longer valid (NULL = 2FA not confirmed yet)
);
CREATE TABLE IF NOT EXISTS recovery_codes (
    code_hash  TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL
);
"""


class Connection(sqlite3.Connection):
    """Connection that counts the changes to tickets and replies (summary of the backfill)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.changes: Counter[str] = Counter()


def _create(conn: Connection) -> None:
    # On a file just created SQLite refuses at once, without waiting for `timeout`, if another connection is turning on
    # WAL at the same moment. No need to retry: the mode stays saved in the file.
    with suppress(sqlite3.OperationalError):
        conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    if get_state(conn, "assignments_since") is None:  # Freshdesk does not give the past ones
        set_state(conn, "assignments_since", _now())
    conn.execute("PRAGMA user_version=1")  # last: whoever finds it knows that everything is there


def connect(path: Path | str) -> Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False, factory=Connection, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=NORMAL")
    if not conn.execute("PRAGMA user_version").fetchone()[0]:
        _create(conn)
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """The writes in here are saved together or not at all, and nobody else writes between its reads and its writes. A single
    statement does not need it. Everyone else who writes waits: no requests to Freshdesk and no password hashes in here."""
    if conn.in_transaction:     # part of a larger one
        yield
        return
    conn.execute("BEGIN IMMEDIATE")  # a plain BEGIN that reads first is refused at once, without waiting for `timeout`
    with conn:
        yield


DAY = "date({} * 86400, 'unixepoch')".format  # YYYY-MM-DD
ISO = "strftime('%Y-%m-%dT%H:%M:%SZ', {}, 'unixepoch')".format

# Accounts that reply automatically (BOT_AGENT_IDS, see set_bots): they are not agents.
BOTS = "(SELECT value FROM json_each((SELECT value FROM sync_state WHERE key = 'bot_agent_ids')))"
NOT_BOT = f"(responder_id IS NULL OR responder_id NOT IN {BOTS})"

SOURCE_FORWARD = 8  # ticket forwarded by email
VISIBLE = (0, 2, SOURCE_FORWARD)  # sources of the messages a customer can read: reply, note, forward. See replace_conversations

# messages.kind: the customer can read it (even if Freshdesk calls it a private note), private note, written by the customer
REPLY, NOTE, CUSTOMER = 0, 1, 2
PUBLIC_REPLY = f"kind = {REPLY} AND user_id NOT IN {BOTS}"

# The bot's tickets are ignored, except those an agent also replied to before handing them to the bot.
COUNTED = f"({NOT_BOT} OR EXISTS (SELECT 1 FROM work WHERE ticket_id = tickets.id AND replies))"

STATUS_DONE = (4, 5)  # resolved, closed
SOURCE_OUTBOUND = 10  # ticket opened by us, writing to the customer

# Tickets whose conversations must be read (1 API credit each): updated after the last reading and, if it is
# known when an agent last replied, only with new and useful replies. For tickets that are not open, replies
# before `replies_since` (start of the import) are not needed, unless an agent handled the ticket from then on: it may be
# the approval of an earlier reply of the bot. Open ones are read again at every update: the customer may have written
# again and be waiting.
_REPLIES_SINCE = "COALESCE(unixepoch((SELECT value FROM sync_state WHERE key = 'replies_since')), 0)"
NEEDS_CONVERSATIONS = f"""{TO_READ}
    AND (agent_responded_at IS NULL OR status = {STATUS_OPEN} OR forwarded
         OR agent_responded_at >= {_REPLIES_SINCE}
         OR EXISTS (SELECT 1 FROM first_handled WHERE ticket_id = id AND at >= {_REPLIES_SINCE}))"""

# Work of the agents: the replies (reply = 1) and the approval of an automatic reply (reply = 0), that is the
# ticket set to pending, resolved or closed when only the bot had written to the customer. Once per ticket.
_EVENTS = f"""(
    SELECT ticket_id, user_id, at, day, hour, 1 AS reply FROM messages WHERE {PUBLIC_REPLY}
    UNION ALL
    SELECT ticket_id, user_id, at, day, hour, 0 FROM first_handled h
    WHERE user_id NOT IN {BOTS}
      AND EXISTS (SELECT 1 FROM messages WHERE ticket_id = h.ticket_id AND at <= h.at AND kind = {REPLY} AND user_id IN {BOTS})
      AND NOT EXISTS (SELECT 1 FROM messages WHERE ticket_id = h.ticket_id AND at <= h.at AND {PUBLIC_REPLY}))"""


def _save_work(conn: sqlite3.Connection, ticket_id: int | None = None) -> None:
    """Computes again the work on the ticket (None = on all of them), in the transaction of whoever changed its messages."""
    one = "" if ticket_id is None else "WHERE ticket_id = :ticket"
    conn.execute(f"DELETE FROM work {one}", {"ticket": ticket_id})
    conn.execute(f"""
        INSERT INTO work (day, user_id, hour, ticket_id, replies, is_new, ticket_days, first_at, colleague_id, reopened)
        WITH e AS MATERIALIZED (SELECT * FROM {_EVENTS} {one}), h AS (
            SELECT ticket_id, user_id, day, hour, SUM(reply) AS replies, MIN(at) AS at,
                   MIN(MIN(at)) OVER (PARTITION BY ticket_id, user_id, day) AS first_at,
                   day = MIN(day) OVER (PARTITION BY ticket_id, user_id) AS is_new,
                   DENSE_RANK() OVER (PARTITION BY ticket_id ORDER BY day) AS ticket_days
            FROM e GROUP BY ticket_id, user_id, day, hour)
        SELECT day, user_id, hour, ticket_id, replies, is_new, ticket_days, CASE WHEN at = first_at THEN at END,
               CASE WHEN at = first_at AND is_new THEN (
                   SELECT user_id FROM messages WHERE ticket_id = h.ticket_id AND user_id != h.user_id AND at < h.at AND {PUBLIC_REPLY}
                   ORDER BY at DESC, id DESC LIMIT 1) END,
               CASE WHEN at = first_at AND NOT is_new THEN EXISTS (
                   SELECT 1 FROM messages WHERE ticket_id = h.ticket_id AND kind = {CUSTOMER} AND at < h.at
                   AND at > (SELECT MAX(at) FROM e WHERE ticket_id = h.ticket_id AND at < h.at)) END
        FROM h""", {"ticket": ticket_id})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _seconds(value: str | None) -> int | None:
    return None if value is None else int(parse_utc(value).timestamp())


def _day(d: date) -> int:
    return d.toordinal() - 719163  # days since 1970-01-01


# --- writing ---------------------------------------------------------------
def _left_open_at(t: dict, was_open: bool) -> str | None:
    """When the ticket left the Open status: from the stats, or now if the sync has just seen it change."""
    if t.get("status") in (None, STATUS_OPEN) or t.get("responder_id") is None:
        return None
    if stats := t.get("stats"):
        if stats.get("pending_since"):
            return stats["pending_since"]
        at = stats.get("status_updated_at")
        # for a closed ticket Freshdesk only gives the closing date, often a bulk one weeks later: valid only if it is close
        if at and not was_open and t["status"] in STATUS_DONE and parse_utc(at) - parse_utc(t["created_at"]) > timedelta(days=1):
            return None
        return at
    return t.get("updated_at") if was_open else None


def upsert_tickets(conn: Connection, tickets: list[dict], tz: ZoneInfo) -> int:
    rows = []
    for t in tickets:
        local = parse_utc(t["created_at"]).astimezone(tz)
        stats = t.get("stats") or {}
        rows.append((
            t["id"], _seconds(t["created_at"]), _day(local.date()), local.hour, t.get("responder_id"),
            # asked by number, a deleted or spam ticket still comes with the status it had
            None if t.get("deleted") or t.get("spam") else t.get("status"),
            t.get("priority"), t.get("source"), _seconds(t.get("updated_at")),
            t.get("subject"), _seconds(t.get("due_by")), _seconds(t.get("fr_due_by")),
            # field not documented by Freshdesk: if it disappears, the ticket is read anyway
            _seconds(stats["agent_responded_at"]) or 0 if "agent_responded_at" in stats else None,
            _seconds(stats.get("status_updated_at")) or 0 if stats else None,
        ))
    with transaction(conn):  # server and backfill together would record the same handover twice
        before = conn.execute(
            f"SELECT id, updated_at, responder_id, status FROM tickets WHERE id IN ({','.join('?' * len(tickets))})",
            [t["id"] for t in tickets]).fetchall()
        known = {r["id"]: r["updated_at"] for r in before}
        assigned = {r["id"]: r["responder_id"] for r in before}
        was_open = {r["id"] for r in before if r["status"] == STATUS_OPEN}
        updated = {t["id"]: _seconds(t.get("updated_at")) for t in tickets}
        for t in tickets:
            if (updated[t["id"]] or 0) >= (known.get(t["id"]) or 0) and (at := _left_open_at(t, t["id"] in was_open)):
                local = parse_utc(at).astimezone(tz)
                if conn.execute("INSERT OR IGNORE INTO first_handled VALUES (?,?,?,?,?)",
                                (t["id"], t["responder_id"], _seconds(at), _day(local.date()), local.hour)).rowcount and t["id"] in known:
                    _save_work(conn, t["id"])  # a new ticket has no messages yet
        conn.executemany(  # from nobody and without earlier changes: the first assignment, never a handover
            """INSERT INTO assignment_changes (ticket_id, from_id, to_id, changed_at) SELECT ?1, ?2, ?3, ?4
               WHERE ?2 IS NOT NULL OR EXISTS (SELECT 1 FROM assignment_changes WHERE ticket_id = ?1)""",
            [(t["id"], assigned[t["id"]], t.get("responder_id"), updated[t["id"]]) for t in tickets
             if t["id"] in assigned and assigned[t["id"]] != t.get("responder_id")
             # data older than the saved one is ignored below: it is not a handover
             and updated[t["id"]] and updated[t["id"]] >= (known[t["id"]] or 0)])
        conn.executemany(
            """INSERT INTO tickets (id, created_at, created_day, created_hour, responder_id, status, priority, source, updated_at,
                   subject, due_by, fr_due_by, agent_responded_at, status_since)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                   created_at=excluded.created_at,
                   created_day=excluded.created_day,
                   created_hour=excluded.created_hour,
                   responder_id=excluded.responder_id,
                   status=excluded.status,
                   priority=excluded.priority,
                   source=excluded.source,
                   updated_at=excluded.updated_at,
                   subject=COALESCE(excluded.subject, subject),
                   due_by=COALESCE(excluded.due_by, due_by),
                   fr_due_by=COALESCE(excluded.fr_due_by, fr_due_by),
                   -- updated without stats: the last reply is no longer known, the conversations must be read again
                   agent_responded_at=CASE
                       WHEN excluded.agent_responded_at IS NULL AND excluded.updated_at IS tickets.updated_at
                       THEN tickets.agent_responded_at ELSE excluded.agent_responded_at END,
                   -- without stats the known one holds, until the status changes
                   status_since=COALESCE(excluded.status_since,
                                         CASE WHEN excluded.status IS tickets.status THEN tickets.status_since END)
               -- never overwrite with older data (e.g. a search index lagging behind)
               WHERE tickets.updated_at IS NULL OR excluded.updated_at IS NULL
                     OR excluded.updated_at >= tickets.updated_at""",
            rows,
        )
    conn.changes["tickets_added"] += sum(t["id"] not in known for t in tickets)
    conn.changes["tickets_updated"] += sum(t["id"] in known and (updated[t["id"]] or 0) > (known[t["id"]] or 0) for t in tickets)
    return len(rows)


def upsert_agents(conn: sqlite3.Connection, agents: list[dict]) -> None:
    with transaction(conn):
        conn.executemany(
            """INSERT INTO agents (id, name, email, active) VALUES (?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, email=excluded.email, active=excluded.active""",
            [
                (
                    a["id"],
                    (a.get("contact") or {}).get("name") or a.get("name") or f"Agent {a['id']}",
                    (a.get("contact") or {}).get("email") or a.get("email"),
                    1 if (a.get("contact") or {}).get("active", True) else 0,
                )
                for a in agents
            ],
        )


def ensure_placeholder_agents(conn: sqlite3.Connection) -> None:
    """Creates a temporary name for the agents seen in tickets/replies but not in /agents."""
    missing = conn.execute(     # looked for before writing: with many tickets it is slow, and whoever writes would wait
        """SELECT responder_id FROM tickets WHERE responder_id IS NOT NULL
           UNION SELECT user_id FROM work WHERE replies EXCEPT SELECT id FROM agents""").fetchall()
    conn.executemany("INSERT OR IGNORE INTO agents VALUES (?, 'Agent ' || ?1, NULL, 1)", missing)


def _emails(*fields: str | list[str] | None) -> set[str]:
    return {address.lower() for _, address in
            getaddresses([v for f in fields for v in (f if isinstance(f, list) else [f]) if v]) if address}


def replace_conversations(conn: Connection, ticket_id: int, convs: list[dict],
                          tz: ZoneInfo, ticket_updated_at: str | None) -> int:
    """Replaces the messages of the ticket and marks it as read."""
    rows = []
    forwarded = any(c.get("source") == SOURCE_FORWARD and not c.get("incoming") and c.get("user_id") is not None for c in convs)
    # When a ticket is forwarded with the customer in copy, the emails that follow show up as private notes: if the
    # customer's address is among the recipients, they were received. Internal notes have no recipients.
    addresses = set().union(*(_emails(c.get("from_email") if c.get("incoming") else c.get("to_emails"))
                              for c in convs if not c.get("private") and c.get("source") == 0))
    for c in convs:
        incoming = bool(c.get("incoming"))
        if not incoming and c.get("user_id") is None:
            continue
        private = c.get("private") and not addresses & _emails(c.get("to_emails"), c.get("cc_emails"), c.get("bcc_emails"))
        if incoming or private or c.get("source") in VISIBLE:
            local = parse_utc(c["created_at"]).astimezone(tz)
            who = (None, _seconds(c["created_at"]), None, None, CUSTOMER) if incoming else \
                (c["user_id"], _seconds(c["created_at"]), _day(local.date()), local.hour, NOTE if private else REPLY)
            rows.append((ticket_id, c["id"], *who))
    replies = lambda: {r["id"] for r in conn.execute(f"SELECT id FROM messages WHERE ticket_id = ? AND {PUBLIC_REPLY}", (ticket_id,))}
    with transaction(conn):
        if conn.execute("SELECT 1 FROM tickets WHERE id = ? AND read_for > ?", (ticket_id, _seconds(ticket_updated_at))).fetchone():
            return 0    # the other process (server or backfill) has already saved a newer answer
        before = replies()
        conn.execute("DELETE FROM messages WHERE ticket_id = ?", (ticket_id,))
        conn.executemany("INSERT OR REPLACE INTO messages VALUES (?,?,?,?,?,?,?)", rows)
        conn.execute("UPDATE tickets SET read_for = COALESCE(?, 0), forwarded = ? WHERE id = ?",
                     (_seconds(ticket_updated_at), forwarded, ticket_id))
        after = replies()
        _save_work(conn, ticket_id)
    conn.changes["replies_added"] += len(after - before)
    conn.changes["replies_removed"] += len(before - after)
    return sum(r[2] is not None for r in rows)


def mark_unreadable(conn: sqlite3.Connection, ticket_id: int, ticket_updated_at: str | None, gone: bool) -> None:
    """Conversations that cannot be read: no retry, and the replies already saved are kept. A deleted ticket
    stays in the statistics but without a status, so not among the waiting customers."""
    with transaction(conn):
        conn.execute("UPDATE tickets SET read_for = COALESCE(?, 0) WHERE id = ?", (_seconds(ticket_updated_at), ticket_id))
        if gone:
            conn.execute("UPDATE tickets SET status = NULL WHERE id = ?", (ticket_id,))


def read_again_if_different(conn: Connection, tickets: list[dict]) -> list[int]:
    """Marks as to be read, and returns, the tickets that differ from what Freshdesk says now: missing, older, or without the last
    message of one of the two sides. A later message of ours is fine: after a forward Freshdesk does not update its dates."""
    saved = {r["id"]: r for r in _rows(conn, f"""
        SELECT id, updated_at, read_for, COALESCE((SELECT MAX(at) FROM messages WHERE ticket_id = t.id AND kind = {REPLY}), 0) AS agent,
               COALESCE((SELECT MAX(at) FROM messages WHERE ticket_id = t.id AND kind = {CUSTOMER}), 0) AS customer
        FROM tickets t WHERE id IN (SELECT value FROM json_each(?))""", (json.dumps([t["id"] for t in tickets]),))}

    def differs(t: dict) -> bool:
        ours, stats = saved.get(t["id"]), t.get("stats") or {}
        if ours is None or (ours["updated_at"] or 0) < (_seconds(t["updated_at"]) or 0):
            return True
        return ours["read_for"] is not None and any(   # not read = in the queue, or with no reply that is needed
            (_seconds(stats.get(name)) or 0) > ours[side] + 5       # the two dates can be some seconds apart
            for name, side in (("agent_responded_at", "agent"), ("requester_responded_at", "customer")))

    found = [t["id"] for t in tickets if differs(t)]
    conn.executemany("UPDATE tickets SET read_for = NULL WHERE id = ?", [(id,) for id in found])
    return found


def tickets_without_dates(conn: sqlite3.Connection, since: float = 0) -> list[sqlite3.Row]:
    """Open ones without the date they were opened, and those handled with only the bot's reply at an unknown time.
    `late`: closed over a day after the opening, which says nothing (see _left_open_at): no need to ask.
    `since`: only those updated from that instant on."""
    return conn.execute(
        f"""SELECT id, late FROM (
                SELECT id, 1 AS open, 0 AS late, updated_at FROM tickets WHERE status = {STATUS_OPEN} AND status_since IS NULL
                UNION ALL
                SELECT id, 0, status IN {STATUS_DONE} AND status_since - created_at > 86400, updated_at FROM tickets t
                WHERE status != {STATUS_OPEN} AND responder_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM first_handled WHERE ticket_id = t.id)
                  AND EXISTS (SELECT 1 FROM messages WHERE ticket_id = t.id AND kind = {REPLY} AND user_id IN {BOTS})
                  AND NOT EXISTS (SELECT 1 FROM messages WHERE ticket_id = t.id AND {PUBLIC_REPLY}))
            WHERE COALESCE(updated_at, 0) >= ? ORDER BY open DESC, updated_at DESC""", (since,)).fetchall()


def mark_dates_missing(conn: sqlite3.Connection, ticket_id: int) -> None:
    """If Freshdesk did not give them, they are not asked again."""
    with transaction(conn):
        conn.execute("UPDATE tickets SET status_since = 0 WHERE id = ? AND status_since IS NULL", (ticket_id,))
        conn.execute(f"INSERT OR IGNORE INTO first_handled (ticket_id) SELECT id FROM tickets WHERE id = ? AND status IS NOT {STATUS_OPEN}",
                     (ticket_id,))


def open_tickets_except(conn: sqlite3.Connection, found: list[int]) -> list[sqlite3.Row]:
    """Open in the database but not found by the search on Freshdesk."""
    return conn.execute(
        f"""SELECT id, {ISO("updated_at")} AS updated_at_utc FROM tickets
            WHERE status = {STATUS_OPEN} AND id NOT IN (SELECT value FROM json_each(?))""",
        (json.dumps(found),)).fetchall()


def tickets_needing_conversations(conn: sqlite3.Connection, limit: int,
                                  oldest_first: bool = False, since: float = 0) -> list[sqlite3.Row]:
    """`since`: only those updated from that instant on."""
    # open ones first: until they are read, "Waiting customers" shows them as to be checked
    return conn.execute(
        f"""SELECT id, {ISO("updated_at")} AS updated_at_utc FROM tickets WHERE COALESCE(updated_at, 0) >= ? AND {NEEDS_CONVERSATIONS}
            ORDER BY status IS {STATUS_OPEN} DESC, updated_at {"ASC" if oldest_first else "DESC"} LIMIT ?""",
        (since, limit),
    ).fetchall()


def ticket_needing_conversations(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row | None:
    """The ticket, if its conversations are still to be read (another process may have just read them)."""
    return conn.execute(f"SELECT id, {ISO('updated_at')} AS updated_at_utc FROM tickets WHERE id = ? AND {NEEDS_CONVERSATIONS}",
                        (ticket_id,)).fetchone()


def conversations_backlog(conn: sqlite3.Connection) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM tickets WHERE {NEEDS_CONVERSATIONS}").fetchone()[0]


def conversations_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM messages WHERE user_id IS NOT NULL").fetchone()[0]


def placeholder_agent_ids(conn: sqlite3.Connection) -> list[int]:
    """Agents seen in the tickets whose name is not known yet, bots excluded."""
    return [r[0] for r in conn.execute(
        f"SELECT id FROM agents WHERE name = 'Agent ' || id AND id NOT IN {BOTS} ORDER BY id")]


def get_state(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_state(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    conn.execute(
        "INSERT INTO sync_state (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def set_bots(conn: sqlite3.Connection, ids: list[int]) -> None:
    value = json.dumps(ids)
    with transaction(conn):
        if get_state(conn, "bot_agent_ids") != value:
            set_state(conn, "bot_agent_ids", value)
            _save_work(conn)


# --- reading ---------------------------------------------------------------
def _rows(conn: sqlite3.Connection, sql: str, params: Sequence | dict = ()) -> list[dict]:
    """All the rows in one step, as JSON. Python's sqlite3 lets the other threads run at every row and then waits for its turn:
    with someone else's request under way, reading 2,500 rows one by one takes seconds instead of milliseconds."""
    names = [c[0] for c in conn.execute(f"SELECT * FROM ({sql}) LIMIT 0", params).description]
    text = conn.execute(f"SELECT json_group_array(json_array({', '.join(names)})) FROM ({sql})", params).fetchone()[0]
    return [dict(zip(names, values)) for values in json.loads(text)]


def has_tickets(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM tickets LIMIT 1").fetchone() is not None


def agent_names(conn: sqlite3.Connection) -> dict[int, str]:
    return dict(conn.execute("SELECT id, name FROM agents").fetchall())


def list_agents(conn: sqlite3.Connection) -> list[dict]:
    """Agents, bots excluded; `open_tickets`: open and assigned now, without those pending or waiting on a third party."""
    return _rows(
        conn,
        f"""SELECT a.id, a.name, a.email, a.active,
                  (SELECT COUNT(*) FROM tickets t WHERE t.responder_id = a.id AND t.status = {STATUS_OPEN}) AS open_tickets
           FROM agents a WHERE a.id NOT IN {BOTS} ORDER BY a.name COLLATE NOCASE""")


def hourly_rows(conn: sqlite3.Connection, day: date) -> list[dict]:
    return _rows(
        conn,
        f"""SELECT created_hour AS hour, responder_id, COUNT(*) AS n
           FROM tickets WHERE created_day = ? AND {COUNTED} GROUP BY 1, 2""", (_day(day),))


def daily_rows(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    return _rows(
        conn,
        f"""SELECT {DAY("created_day")} AS day, responder_id, COUNT(*) AS n
           FROM tickets WHERE created_day BETWEEN ? AND ? AND {COUNTED} GROUP BY created_day, responder_id""",
        (_day(start), _day(end)))


# --- metrics on the work of the agents ---------------------------------------
# How to count each metric on the rows of `work`: per day, and per hour of the day. "Old" tickets: that agent had already
# worked on them on an earlier day.
_TAKEN = "SUM(is_new AND first_at IS NOT NULL)"
_PER_DAY = {"taken": _TAKEN, "old": "SUM(NOT is_new AND first_at IS NOT NULL)", "worked": "COUNT(first_at)", "replies": "SUM(replies)"}
_PER_HOUR = {"taken": _TAKEN, "old": "SUM(NOT is_new)", "worked": "COUNT(*)", "replies": "SUM(replies)"}


def metric_hourly_rows(conn: sqlite3.Connection, metric: str, day: date) -> list[dict]:
    """(hour, responder_id, n) for taken/replies; for worked and old (hour, responder_id, ticket_id)."""
    if metric in ("worked", "old"):
        return _rows(conn, f"""SELECT hour, user_id AS responder_id, ticket_id FROM work
                                WHERE day = ? {"AND NOT is_new" if metric == "old" else ""}""", (_day(day),))
    return _rows(conn, f"SELECT hour, user_id AS responder_id, {_PER_HOUR[metric]} AS n FROM work WHERE day = ? GROUP BY 1, 2 HAVING n",
                        (_day(day),))


def metric_daily_rows(conn: sqlite3.Connection, metric: str, start: date, end: date) -> list[dict]:
    """(day, responder_id, n) per day: worked and old = distinct tickets in the day."""
    return _rows(conn, f"""SELECT {DAY("day")} AS day, user_id AS responder_id, {_PER_DAY[metric]} AS n
                            FROM work WHERE day BETWEEN ? AND ? GROUP BY work.day, user_id HAVING n""", (_day(start), _day(end)))


def heatmap_by_day(conn: sqlite3.Connection, metric: str, start: date, end: date, agents: list[int]) -> list[dict]:
    """(day, hour, n) of the agents together; no id = everyone."""
    created = metric == "created"
    table, day, hour, user = ("tickets", "created_day", "created_hour", "responder_id") if created else ("work", "day", "hour", "user_id")
    return _rows(
        conn,
        f"""SELECT {DAY("d")} AS day, hour, SUM(n) AS n FROM (
                SELECT {day} AS d, {hour} AS hour, {"COUNT(*)" if created else _PER_HOUR[metric]} AS n FROM {table}
                WHERE {day} BETWEEN :start AND :end AND {COUNTED if created else 1}
                      {"" if not agents else f"AND {user} IN (SELECT value FROM json_each(:agents))"}
                GROUP BY {day}, {hour if created else "user_id, hour"})
            GROUP BY d, hour HAVING SUM(n)""", {"start": _day(start), "end": _day(end), "agents": json.dumps(agents)})


def work_rows(conn: sqlite3.Connection, start: date, end: date, agent: int | None = None) -> list[dict]:
    """One row per agent, ticket and day of work on it; `replies` is 0 if the agent only approved the bot's reply.
    `colleague_id`: the last other agent who had already replied to the customer; `reopened`: the customer wrote after the last work on it."""
    return _rows(
        conn,
        f"""WITH r AS (
                SELECT day, user_id, ticket_id, SUM(replies) AS replies, is_new, MAX(first_at) AS at,
                       MAX(colleague_id) AS colleague_id, MAX(reopened) AS reopened
                FROM work WHERE day BETWEEN ? AND ? {"" if agent is None else "AND user_id = ?"} GROUP BY day, user_id, ticket_id)
            SELECT r.user_id AS agent_id, r.ticket_id, {DAY("r.day")} AS day, r.replies,
                   {ISO("t.created_at")} AS created_at_utc, {DAY("t.created_day")} AS created_local_date, t.responder_id, t.subject, t.status,
                   r.is_new, r.colleague_id, r.reopened
            FROM r JOIN tickets t ON t.id = r.ticket_id
            ORDER BY r.day, r.at, r.user_id, r.ticket_id""", (_day(start), _day(end), *([] if agent is None else [agent])))


def work_by_day(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    """The same work, counted per day and agent."""
    return _rows(
        conn,
        f"""SELECT {DAY("w.day")} AS day, user_id AS agent_id, COUNT(first_at) AS worked, {_TAKEN} AS new, SUM(replies) AS replies,
                   COALESCE(SUM(reopened), 0) AS reopened
            FROM work w WHERE day BETWEEN ? AND ? GROUP BY w.day, user_id ORDER BY w.day, MIN(first_at)""", (_day(start), _day(end)))


def colleagues(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    """New tickets a colleague had already replied to: `taken` = now assigned to the agent, `n` = all of them."""
    return _rows(
        conn,
        """SELECT user_id AS agent_id, colleague_id, SUM(t.responder_id IS user_id) AS taken, COUNT(*) AS n
           FROM work JOIN tickets t ON t.id = ticket_id
           WHERE day BETWEEN ? AND ? AND colleague_id IS NOT NULL GROUP BY 1, 2 ORDER BY MIN(first_at)""",
        (_day(start), _day(end)))


def long_tickets(conn: sqlite3.Connection, start: date, end: date, min_days: int, agents: list[int]) -> list[dict]:
    """Tickets worked in the period (by the agents asked for; no id = everyone) that up to `end` have taken at least
    `min_days` different days, counted since they exist. One row per ticket and agent, longest first."""
    return _rows(
        conn,
        """WITH l AS (
                SELECT ticket_id, MAX(ticket_days) AS days FROM work
                WHERE day BETWEEN :start AND :end AND ticket_days >= :min_days GROUP BY 1),
            w AS (
                SELECT l.ticket_id, l.days, user_id, COUNT(DISTINCT day) AS agent_days, MAX(day) >= :start AS now
                FROM l CROSS JOIN work ON work.ticket_id = l.ticket_id WHERE day <= :end GROUP BY 1, 3)
            SELECT w.ticket_id, w.days, w.user_id AS agent_id, w.agent_days, t.subject, t.status
            FROM w JOIN tickets t ON t.id = w.ticket_id
            WHERE :agents = '[]' OR w.ticket_id IN (SELECT ticket_id FROM w WHERE now AND user_id IN (SELECT value FROM json_each(:agents)))
            ORDER BY w.days DESC, w.ticket_id DESC, w.agent_days DESC, w.user_id""",
        {"start": _day(start), "end": _day(end), "min_days": min_days, "agents": json.dumps(agents)})


# Handovers from one agent to another. A ticket escalated to a group stays without an assignee for a while
# (A -> nobody -> B) or goes through the bot: whoever takes it still receives it from the last agent who had it.
_HANDOVERS = f"""(
    SELECT id, ticket_id, to_id, changed_at,
           (SELECT from_id FROM assignment_changes WHERE ticket_id = a.ticket_id AND id <= a.id
              AND from_id IS NOT NULL AND from_id NOT IN {BOTS}
            ORDER BY id DESC LIMIT 1) AS from_id
    FROM assignment_changes a WHERE to_id IS NOT NULL AND to_id NOT IN {BOTS})"""


def handovers(conn: sqlite3.Connection, start: datetime, end: datetime) -> list[dict]:
    """Those recorded from `start` up to `end`, excluded."""
    return _rows(
        conn,
        f"""SELECT h.ticket_id, h.from_id, h.to_id, {ISO("h.changed_at")} AS changed_at_utc, t.subject
            FROM {_HANDOVERS} h CROSS JOIN tickets t ON t.id = h.ticket_id
            WHERE h.changed_at >= ? AND h.changed_at < ? AND h.from_id != h.to_id ORDER BY h.changed_at, h.id""",
        (int(start.timestamp()), int(end.timestamp())))


def estimated_handovers(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    """New tickets a colleague had already replied to and now assigned to the agent, except the handovers already recorded."""
    return _rows(
        conn,
        f"""SELECT {DAY("day")} AS day, colleague_id AS from_id, user_id AS to_id, ticket_id, subject
            FROM work CROSS JOIN tickets t ON t.id = ticket_id
            WHERE day BETWEEN ? AND ? AND colleague_id IS NOT NULL AND t.responder_id = user_id
              AND NOT EXISTS (SELECT 1 FROM {_HANDOVERS} WHERE ticket_id = t.id AND to_id = user_id AND from_id != to_id)
            ORDER BY work.day, first_at, user_id, ticket_id""", (_day(start), _day(end)))


# --- waiting customers ----------------------------------------------------------
def open_tickets(conn: sqlite3.Connection) -> list[dict]:
    """Open tickets, without the bot's, with the last word of each side. `unanswered`: customer messages after the last
    reply from an agent (JSON, oldest first); `last_note`: who wrote it and when (JSON); `to_read`: there are messages not read yet."""
    return _rows(
        conn,
        f"""WITH o AS (
                SELECT t.*, ({NEEDS_CONVERSATIONS}) AS to_read,
                       COALESCE((SELECT MAX(at) FROM messages WHERE ticket_id = t.id AND {PUBLIC_REPLY}),
                                CASE WHEN t.source = {SOURCE_OUTBOUND} THEN t.created_at END) AS last_reply
                FROM tickets t WHERE t.status = {STATUS_OPEN} AND {NOT_BOT})
            SELECT id, subject, responder_id, priority, to_read, {ISO("last_reply")} AS last_reply, {ISO("created_at")} AS created_at_utc,
                   {ISO("updated_at")} AS updated_at_utc, {ISO("due_by")} AS due_by_utc, {ISO("fr_due_by")} AS fr_due_by_utc,
                   CASE status_since WHEN 0 THEN '' ELSE {ISO("status_since")} END AS status_since,
                   (SELECT '' || json_group_array({ISO("at")}) FROM (
                        SELECT at FROM messages
                        WHERE ticket_id = o.id AND kind = {CUSTOMER} AND at > COALESCE(o.last_reply, 0) ORDER BY 1)) AS unanswered,
                   (SELECT '' || json_array(user_id, {ISO("at")}) FROM messages
                    WHERE ticket_id = o.id AND kind = {NOTE} AND user_id NOT IN {BOTS} ORDER BY at DESC LIMIT 1) AS last_note
            FROM o""")


# --- groups of agents (local only) --------------------------------------------
class GroupNameTaken(ValueError):
    pass


def _group(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "ids": json.loads(row["agent_ids"])}


def list_groups(conn: sqlite3.Connection) -> list[dict]:
    return [_group(r) for r in conn.execute("SELECT * FROM agent_groups ORDER BY name COLLATE NOCASE")]


def get_group(conn: sqlite3.Connection, group_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM agent_groups WHERE id = ?", (group_id,)).fetchone()
    return _group(row) if row else None


def create_group(conn: sqlite3.Connection, name: str, ids: list[int]) -> dict:
    now = _now()
    try:
        cur = conn.execute(
            "INSERT INTO agent_groups (name, agent_ids, created_at, updated_at) VALUES (?,?,?,?)",
            (name, json.dumps(ids), now, now))
    except sqlite3.IntegrityError:
        raise GroupNameTaken(name)
    return get_group(conn, cur.lastrowid)  # pyright: ignore[reportReturnType, reportArgumentType]: just created, it is there


def update_group(conn: sqlite3.Connection, group_id: int, name: str | None, ids: list[int] | None) -> dict | None:
    try:    # only what was asked: another administrator may be changing the rest
        conn.execute("UPDATE agent_groups SET name = COALESCE(?, name), agent_ids = COALESCE(?, agent_ids), updated_at = ? WHERE id = ?",
                     (name, None if ids is None else json.dumps(ids), _now(), group_id))
    except sqlite3.IntegrityError:
        raise GroupNameTaken(name)
    return get_group(conn, group_id)


def delete_group(conn: sqlite3.Connection, group_id: int) -> bool:
    deleted = conn.execute("DELETE FROM agent_groups WHERE id = ?", (group_id,)).rowcount
    return bool(deleted)


# --- exceptions to the working calendar (local only) ---------------------------
def list_overrides(conn: sqlite3.Connection, start: date, end: date) -> dict[date, dict]:
    rows = conn.execute(
        "SELECT day, kind, note FROM calendar_overrides WHERE day BETWEEN ? AND ? ORDER BY day",
        (start.isoformat(), end.isoformat()))
    return {date.fromisoformat(r["day"]): {"kind": r["kind"], "note": r["note"]} for r in rows}


def set_override(conn: sqlite3.Connection, day: date, kind: str, note: str | None) -> None:
    conn.execute(
        """INSERT INTO calendar_overrides (day, kind, note, updated_at) VALUES (?,?,?,?)
           ON CONFLICT(day) DO UPDATE SET kind=excluded.kind, note=excluded.note, updated_at=excluded.updated_at""",
        (day.isoformat(), kind, note, _now()))


def delete_override(conn: sqlite3.Connection, day: date) -> bool:
    deleted = conn.execute("DELETE FROM calendar_overrides WHERE day = ?", (day.isoformat(),)).rowcount
    return bool(deleted)


def ticket_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]


def complete_since(conn: sqlite3.Connection) -> str | None:
    """Since which (local) day the data are complete."""
    return get_state(conn, "complete_since")


# --- users and sessions of the dashboard (local only) ---------------------------
class UserNameTaken(ValueError):
    pass


_USERS = """SELECT u.*, EXISTS (SELECT 1 FROM totp WHERE user_id = u.id AND last_step IS NOT NULL) AS totp,
                   (SELECT COUNT(*) FROM recovery_codes WHERE user_id = u.id) AS recovery_codes,
                   (SELECT language FROM user_language WHERE user_id = u.id) AS language FROM users u"""


def list_users(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(f"{_USERS} ORDER BY name COLLATE NOCASE").fetchall()


def get_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute(f"{_USERS} WHERE id = ?", (user_id,)).fetchone()


def find_user(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return conn.execute(f"{_USERS} WHERE name = ?", (name,)).fetchone()


def first_admin(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(f"{_USERS} WHERE admin AND NOT must_change ORDER BY id LIMIT 1").fetchone()


def create_user(conn: sqlite3.Connection, name: str, password_hash: str, admin: bool, must_change: bool) -> sqlite3.Row:
    try:
        cur = conn.execute("INSERT INTO users (name, password, admin, must_change, created_at) VALUES (?,?,?,?,?)",
                           (name, password_hash, admin, must_change, _now()))
    except sqlite3.IntegrityError:
        raise UserNameTaken(name)
    return get_user(conn, cur.lastrowid)  # pyright: ignore[reportReturnType, reportArgumentType]: just created, it is there


def set_password(conn: sqlite3.Connection, user_id: int, password_hash: str, must_change: bool, verified: str | None = None) -> bool:
    """Whoever was signed in with the previous password is signed out, and their browser no longer counts as known.
    `verified` is the hash just checked: if it has changed meanwhile nothing is saved, or a request already under way
    would undo a reset made by an administrator."""
    with transaction(conn):
        done = conn.execute("UPDATE users SET password = ?, must_change = ? WHERE id = ? AND password = COALESCE(?, password)",
                            (password_hash, must_change, user_id, verified)).rowcount
        if done:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    return bool(done)


def mark_login(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (_now(), user_id))


def set_admin(conn: sqlite3.Connection, user_id: int, admin: bool) -> None:
    conn.execute("UPDATE users SET admin = ? WHERE id = ?", (admin, user_id))


def set_language(conn: sqlite3.Connection, user_id: int, language: str) -> None:
    conn.execute("INSERT OR REPLACE INTO user_language VALUES (?,?)", (user_id, language))


def delete_user(conn: sqlite3.Connection, user_id: int) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_language WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        delete_totp(conn, user_id)


def add_session(conn: sqlite3.Connection, token_hash: str, user_id: int, expires_at: str, forget_before: str) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (forget_before,))
        conn.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash, user_id, expires_at))


def session_user(conn: sqlite3.Connection, token_hash: str, expired: bool = False) -> sqlite3.Row | None:
    """The user of the session. `expired`: even if it has expired, to recognize the browser."""
    return conn.execute(
        f"""{_USERS} JOIN sessions s ON u.id = s.user_id
           WHERE s.token_hash = ? AND (? OR s.expires_at > ?)""", (token_hash, expired, _now())).fetchone()


def expire_session(conn: sqlite3.Connection, token_hash: str) -> None:
    conn.execute("UPDATE sessions SET expires_at = MIN(expires_at, ?) WHERE token_hash = ?", (_now(), token_hash))


def delete_session(conn: sqlite3.Connection, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def get_totp(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM totp WHERE user_id = ?", (user_id,)).fetchone()


def start_totp(conn: sqlite3.Connection, user_id: int, seed: str) -> None:
    conn.execute("""INSERT INTO totp VALUES (?,?,NULL)
                    ON CONFLICT (user_id) DO UPDATE SET seed = excluded.seed WHERE last_step IS NULL""", (user_id, seed))


def confirm_totp(conn: sqlite3.Connection, user_id: int, step: int, code_hashes: list[str]) -> bool:
    """Turns on 2FA with its recovery codes. False if it had been turned on meanwhile. The sessions are deleted, not
    expired: a browser that signed in with only the password must not count as known."""
    with transaction(conn):
        done = conn.execute("UPDATE totp SET last_step = ? WHERE user_id = ? AND last_step IS NULL", (step, user_id)).rowcount
        if done:
            conn.executemany("INSERT INTO recovery_codes VALUES (?,?)", [(h, user_id) for h in code_hashes])
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    return bool(done)


def use_totp_step(conn: sqlite3.Connection, user_id: int, step: int) -> bool:
    """False if that code, or a later one, has already been used."""
    used = conn.execute("UPDATE totp SET last_step = ? WHERE user_id = ? AND last_step < ?", (step, user_id, step)).rowcount
    return bool(used)


def use_recovery_code(conn: sqlite3.Connection, user_id: int, code_hash: str) -> bool:
    used = conn.execute("DELETE FROM recovery_codes WHERE code_hash = ? AND user_id = ?", (code_hash, user_id)).rowcount
    return bool(used)


def delete_totp(conn: sqlite3.Connection, user_id: int) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM totp WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
