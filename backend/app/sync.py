"""Incremental sync Freshdesk -> SQLite (Freshdesk is only read)."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from . import backfill_job, db, workdays
from .config import Settings
from .freshdesk import FreshdeskClient, FreshdeskError, QuotaPaused, StopRequested, iso_utc, limiter, sees_every_ticket

log = logging.getLogger("sync")

OPEN_REFRESH = timedelta(minutes=30)
CONV_PER_CYCLE = 300                 # tickets whose conversations are read in each cycle
OVERLAP = timedelta(minutes=5)       # margin, so no update at the boundary is lost
AGENTS_REFRESH = timedelta(hours=1)
SCOPE_REFRESH = timedelta(hours=1)
CHECK_DAYS = 14                      # how far back the nightly check goes
CHECK_EVERY = timedelta(hours=20)    # less than a day, or it would start a little later every night
CHECK_ANYWAY = timedelta(hours=48)   # with WORK_HOURS=00-24, or a computer that is off at night, the right moment never comes
BATCH = 500
ARCHIVE_DAYS = 120                   # Freshdesk archives tickets closed and untouched for this many days and no longer lists them
STATS_AFTER = timedelta(hours=1)     # after a longer pause it is worth asking for the stats too

SYNC_PERCENT = 10                    # of the hourly quota, left by the import to the updates: at the busiest hour they need about 5%
IMPORT_SPEED = 0.8                   # of the requests per minute; the rest is for the updates, so together they stay within them

# the page looks for these words, as for "Freshdesk 401"
KEY_CANNOT_READ = "Freshdesk 403 on the replies"
KEY_SEES_PART = "The API key sees only some of the tickets"

_failed: set[int] = set()            # tickets with a 5xx error or a 403: at the end of the queue, not to block the others
_lock = threading.Lock()             # prevents concurrent syncs (loop + backfill)

# Progress (phase, done, total or None, updated_at of the ticket or None): the backfill uses it
# to show how far it is.
Progress = Callable[[str, int, "int | None", "str | None"], None]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def check_scope(conn: sqlite3.Connection, client: FreshdeskClient) -> None:
    """With a key that sees only some tickets the numbers would look complete and be too low: better to stop. A key from the page is
    already checked, but one in .env is not, and its owner can lose the permission later: this is why it is asked every hour.
    What was listed since the last good answer may have gaps: it is listed again once the key is right."""
    checked = db.get_state(conn, "scope_checked_at")
    if checked and _utcnow() - db.parse_utc(checked) < SCOPE_REFRESH:
        return
    try:
        me = client.get_me()
    except FreshdeskError as e:
        if e.status == 401:
            raise
        log.warning("Cannot read /agents/me: %s", e)
        me = {}     # the tickets do not wait for this
    if sees_every_ticket(me):
        db.set_state(conn, "scope_checked_at", db._now())
        return
    with db.transaction(conn):
        reached = db.get_state(conn, "tickets_updated_since")
        if checked and reached and db.parse_utc(checked) < db.parse_utc(reached):
            db.set_state(conn, "tickets_updated_since", checked)
            # "Updated at" goes back too, and after over an hour the list also asks for the dates: without them an approval would be lost
            db.set_state(conn, "last_sync_at", min(checked, db.get_state(conn, "last_sync_at") or checked))
        db.set_state(conn, "overdue_synced_at", None)       # the open ones out of sight were taken for deleted: see sync_open
    raise FreshdeskError(f"{KEY_SEES_PART}: ticket_scope is {me['ticket_scope']}, not 1", 403)


def sync_agents(conn: sqlite3.Connection, client: FreshdeskClient, settings: Settings,
                force: bool = False) -> None:
    last = db.get_state(conn, "agents_synced_at")
    if not force and last and _utcnow() - db.parse_utc(last) < AGENTS_REFRESH:
        return
    try:
        agents = client.list_agents()
        db.upsert_agents(conn, agents)
        db.set_state(conn, "agents_error", None)
        log.info("Agents read from /agents: %d", len(agents))
    except FreshdeskError as e:
        if e.status == 401:  # wrong key: the search would only say that it found nobody
            raise
        # e.g. 403: the key does not belong to an administrator -> search the agents
        if e.status == 403:  # normal when the key is not an administrator's
            log.info("The agent list is for administrators only: using the search")
        else:
            log.warning("Cannot read the /agents list (%s): using the agent search", e)
        _sync_agents_by_search(conn, client, settings.agent_search_terms)
    db.ensure_placeholder_agents(conn)
    missing = db.placeholder_agent_ids(conn)
    if missing:
        log.warning("Agents without a name (%d): %s. Add search terms in Settings (AGENT_SEARCH_TERMS)",
                    len(missing), ", ".join(map(str, missing)))
    db.set_state(conn, "agents_synced_at", db._now())


def _search_terms(client: FreshdeskClient, extra: list[str]) -> list[str]:
    terms: list[str] = []
    try:
        email = client.get_me().get("contact", {}).get("email") or ""
        domain = email.split("@")[-1].split(".")[0] if "@" in email else ""
        if len(domain) >= 2:
            terms.append(domain)  # e.g. "mycompany" finds all the agents @mycompany.com
    except FreshdeskError as e:
        log.warning("Cannot read /agents/me: %s", e)
    terms += [t for t in extra if len(t) >= 2 and t not in terms]
    return terms


def _sync_agents_by_search(conn: sqlite3.Connection, client: FreshdeskClient, extra_terms: list[str]) -> None:
    terms = _search_terms(client, extra_terms)
    found: dict[int, dict] = {}
    errors = []
    for term in terms:
        try:
            for a in client.search_agents(term):
                found[a["id"]] = a
        except FreshdeskError as e:
            errors.append(f"{term}: {e}")
    if found:
        db.upsert_agents(conn, list(found.values()))
    log.info("Agents found with the search (%s): %d", ", ".join(terms) or "no terms", len(found))
    if not found:
        errors.append("No agent found with the search: add search terms in Settings")
    db.set_state(conn, "agents_error", "; ".join(errors) or None)


def first_complete_day(settings: Settings) -> date:
    """First day from which the Freshdesk list still has every ticket (none archived)."""
    return datetime.now(settings.tz).date() - timedelta(days=ARCHIVE_DAYS - 1)


def mark_complete_since(conn: sqlite3.Connection, day) -> None:
    """First day with complete data: every ticket updated since that day is in the DB."""
    with db.transaction(conn):
        current = db.get_state(conn, "complete_since")
        if current is None or day.isoformat() < current:
            db.set_state(conn, "complete_since", day.isoformat())


def _list_completed(conn: sqlite3.Connection, day: date) -> None:
    """Since `day` every ticket is in the DB, but maybe not yet every reply: see _settle_complete_since."""
    with db.transaction(conn):
        pending = db.get_state(conn, "complete_pending")
        db.set_state(conn, "complete_pending", min(pending or day.isoformat(), day.isoformat()))


def _settle_complete_since(conn: sqlite3.Connection) -> None:
    """Once every reply is read the imported days are complete, even if the import was interrupted and the server's
    sync read the last ones."""
    with db.transaction(conn):
        pending = db.get_state(conn, "complete_pending")
        if pending and not db.conversations_backlog(conn):
            mark_complete_since(conn, date.fromisoformat(pending))
            db.set_state(conn, "complete_pending", None)


def _midnight_utc(day: date, settings: Settings) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=settings.tz).astimezone(timezone.utc)


def _complete_since_utc(conn: sqlite3.Connection, settings: Settings) -> datetime | None:
    day = db.get_state(conn, "complete_since")
    return _midnight_utc(date.fromisoformat(day), settings) if day else None


def _extend_replies_since(conn: sqlite3.Connection, since: datetime) -> None:
    """Replies are needed since `since`, or earlier if the DB already covers a previous period."""
    with db.transaction(conn):
        saved = db.get_state(conn, "replies_since")
        db.set_state(conn, "replies_since", iso_utc(min(since, db.parse_utc(saved)) if saved else since))


def _advance_updated_since(conn: sqlite3.Connection, updated_at: str) -> None:
    """Moves the point where the sync resumes forward, never back: another process may have already moved it."""
    with db.transaction(conn):
        current = db.get_state(conn, "tickets_updated_since")
        if current is None or db.parse_utc(updated_at) > db.parse_utc(current):
            db.set_state(conn, "tickets_updated_since", updated_at)


def _download(conn: db.Connection, client: FreshdeskClient, settings: Settings, since: datetime,
              stats: bool, progress: Progress | None, done: int = 0, until: datetime | None = None,
              on_saved: Callable[[str], None] | None = None) -> int:
    """Downloads and saves in batches the tickets updated since `since` (up to `until`)."""
    total = 0
    buf: dict[int, dict] = {}  # a ticket updated during the listing arrives twice: the last one counts

    def save() -> None:
        nonlocal total
        if not buf:
            return
        total += db.upsert_tickets(conn, list(buf.values()), settings.tz)
        last = max((t["updated_at"] for t in buf.values() if t.get("updated_at")), key=db.parse_utc, default=None)
        buf.clear()
        if last:
            _advance_updated_since(conn, last)
            if on_saved:
                on_saved(last)

    try:
        for t in client.list_tickets_updated_since(since, stats=stats):
            if until and t.get("updated_at") and db.parse_utc(t["updated_at"]) >= until:
                break
            buf[t["id"]] = t
            if progress:
                progress("tickets", done + total + len(buf), None, t.get("updated_at"))
            if len(buf) >= BATCH:
                save()
    except StopRequested:
        save()
        raise
    save()
    return total


def _import_since(conn: db.Connection, client: FreshdeskClient, settings: Settings,
                  since: datetime, progress: Progress | None) -> int:
    """Backfill: downloads only what is missing since `since`, resuming an interrupted import."""
    _extend_replies_since(conn, since)
    until = _complete_since_utc(conn, settings)     # from here on the tickets are already in the DB
    n = 0
    if until is None or since < until:
        saved = json.loads(db.get_state(conn, "backfill_progress") or "{}")
        start = since
        if saved.get("from") == iso_utc(since):
            start = max(since, db.parse_utc(saved["reached"]) - OVERLAP)
            log.info("Resuming the interrupted import from %s", start.astimezone(settings.tz).strftime("%d/%m/%Y %H:%M"))

        def reached(updated_at: str) -> None:
            db.set_state(conn, "backfill_progress", json.dumps({"from": iso_utc(since), "reached": updated_at}))

        n = _download(conn, client, settings, start, True, progress, until=until, on_saved=reached)
    if until is not None:
        last = db.get_state(conn, "tickets_updated_since")
        n += _download(conn, client, settings, db.parse_utc(last) - OVERLAP if last else until, True, progress, done=n)
    _list_completed(conn, max(since.astimezone(settings.tz).date(), first_complete_day(settings)))
    return n


def sync_tickets(conn: db.Connection, client: FreshdeskClient, settings: Settings,
                 since: datetime | None = None, progress: Progress | None = None) -> int:
    """Downloads and saves the tickets updated since `since` (or since the last sync)."""
    if since is not None:
        return _import_since(conn, client, settings, since, progress)
    last = db.get_state(conn, "tickets_updated_since")
    if last:
        since = db.parse_utc(last) - OVERLAP
    else:
        # first start without a backfill: from midnight today (local time)
        today = datetime.now(settings.tz).date()
        since = _midnight_utc(today, settings)
        with db.transaction(conn):
            _extend_replies_since(conn, since)
            mark_complete_since(conn, today)
            db.set_state(conn, "tickets_updated_since", iso_utc(since))  # if interrupted, it starts again from here
    synced = db.get_state(conn, "last_sync_at")
    # stats cost 1 more credit per page: not worth it in the continuous cycle
    stats = synced is None or _utcnow() - db.parse_utc(synced) > STATS_AFTER
    return _download(conn, client, settings, since, stats, progress)


def sync_open(conn: db.Connection, client: FreshdeskClient, settings: Settings,
              force: bool = False) -> None:
    """Aligns the open tickets with Freshdesk, every 30 minutes and read-only: loads those not updated recently
    and removes the deleted and spam ones, which the list used by sync_tickets does not report."""
    last = db.get_state(conn, "overdue_synced_at")
    if not force and last and _utcnow() - db.parse_utc(last) < OPEN_REFRESH:
        return
    results, total = client.search_tickets(f"status:{db.STATUS_OPEN}")
    db.upsert_tickets(conn, results, settings.tz)
    over_limit = total > 300
    if over_limit:  # incomplete list: a missing ticket may still be open
        log.warning("Open tickets: there are %d, the Freshdesk search returns 300 at most", total)
    else:
        if total > len(results):
            # the search index also counts tickets the key cannot see (deleted/spam/permissions)
            log.debug("Open tickets search: Freshdesk declares %d tickets and returns %d", total, len(results))
        # the index can lag behind: missing tickets are requested by number
        for row in db.open_tickets_except(conn, [t["id"] for t in results]):
            try:
                ticket = client.get_ticket(row["id"])
            except FreshdeskError as e:
                if (e.status or 0) >= 500:  # only this ticket fails: try again at the next check
                    log.warning("Ticket %s not checked: %s", row["id"], e)
                    continue
                if e.status not in (403, 404):
                    raise
                db.mark_unreadable(conn, row["id"], row["updated_at_utc"], gone=True)
                log.info("Ticket %s can no longer be read (%s): removed from the open ones", row["id"], e.status)
            else:
                db.upsert_tickets(conn, [ticket], settings.tz)
                if ticket.get("deleted") or ticket.get("spam"):
                    log.info("Ticket %s deleted or spam: removed from the open ones", row["id"])
    db.set_state(conn, "open_over_limit", str(total) if over_limit else None)
    db.set_state(conn, "overdue_synced_at", db._now())
    log.info("Open tickets checked: %d results from the search", len(results))


def sync_status_dates(conn: db.Connection, client: FreshdeskClient, settings: Settings, since: float = 0,
                      leave: Callable[[], bool] = lambda: False) -> None:
    """Asks for the dates the list does not give: since when a ticket has been open (for the customer's wait) and when it
    was handled with only the bot's reply (for the agent's work)."""
    for ticket_id, late in db.tickets_without_dates(conn, since):
        if leave():
            break
        try:
            if not late:
                db.upsert_tickets(conn, [client.get_ticket(ticket_id)], settings.tz)
        except FreshdeskError as e:
            if (e.status or 0) >= 500:  # must not stop the others: try again in the next cycle
                log.warning("Dates of ticket %s not read: %s", ticket_id, e)
                continue
            if e.status not in (403, 404):  # deleted or not visible
                raise
        db.mark_dates_missing(conn, ticket_id)


def sync_conversations(conn: db.Connection, client: FreshdeskClient, settings: Settings,
                       limit: int = CONV_PER_CYCLE, progress: Callable[[str | None], None] | None = None,
                       oldest_first: bool = False, since: float = 0, leave: Callable[[], bool] = lambda: False) -> int:
    """Reads the conversations of updated (or never read) tickets. Returns how many tickets were processed.

    A ticket that gives an error goes to the end of the queue and the others go on; the error is raised when only
    such tickets are left, or after 3 in a row: then it is Freshdesk that is not responding.
    403 is about who owns the key: deleted and spam tickets answer 200. If another ticket can be read, only that one is out of
    reach and is skipped. Otherwise the key cannot read any: they stay in the queue, for when it can.
    When `leave` says so, the others wait for the next cycle."""
    todo = db.tickets_needing_conversations(conn, limit + len(_failed), oldest_first, since)
    todo = sorted(todo, key=lambda r: r["id"] in _failed)[:limit]
    done, in_a_row, error = 0, 0, None
    readable, refused = False, []
    for queued in todo:
        if leave():
            break
        row = db.ticket_needing_conversations(conn, queued["id"])
        if row is None:  # read in the meantime by the other process (server or backfill)
            done += 1
            if progress:
                progress(queued["updated_at_utc"])
            continue
        try:
            db.replace_conversations(conn, row["id"], client.list_conversations(row["id"]), settings.tz, row["updated_at_utc"])
            readable = True
        except (FreshdeskError, KeyError, TypeError, ValueError, AttributeError, sqlite3.IntegrityError) as e:
            status = getattr(e, "status", 502) or 0  # a message without the usual fields is like an error of the server
            if status == 404:  # it no longer exists, or it is archived: do not try again
                log.info("Conversations of ticket %s cannot be read (404): skipping", row["id"])
                db.mark_unreadable(conn, row["id"], row["updated_at_utc"], gone=True)
            elif status == 403:
                _failed.add(row["id"])
                refused.append(row)
                if not readable and len(refused) == 3:
                    break
                continue
            elif status >= 500 and in_a_row < 2:
                log.warning("Conversations of ticket %s not read, trying again at the end: %s", row["id"], e)
                _failed.add(row["id"])
                error, in_a_row = e, in_a_row + 1
                continue
            else:
                raise
        _failed.discard(row["id"])
        done, in_a_row = done + 1, 0
        if progress:
            progress(row["updated_at_utc"])
    if refused and not readable:
        raise FreshdeskError(f"{KEY_CANNOT_READ}: the API key is not allowed to read them", 403)
    for row in refused:
        log.info("Conversations of ticket %s cannot be read (403): skipping", row["id"])
        db.mark_unreadable(conn, row["id"], row["updated_at_utc"], gone=False)
        _failed.discard(row["id"])
        done += 1
        if progress:
            progress(row["updated_at_utc"])
    if error and not done:
        raise error
    if todo and not progress:
        log.info("Conversations read for %d tickets (queued: %d)", done, db.conversations_backlog(conn))
    return done


def nightly_check(conn: db.Connection, client: FreshdeskClient, settings: Settings, off_hours: Callable[[datetime], bool],
                  leave: Callable[[], bool] = lambda: False) -> None:
    """Outside the working hours, compares the tickets of the last two weeks with Freshdesk, for 2 credits every 100. The updates
    should not lose anything; if they did, only the tickets that differ are read again, and their work is computed again
    for all their days."""
    now, last, reached, verified = _utcnow(), *(db.get_state(conn, key) for key in ("checked_at", "tickets_updated_since", "complete_since"))
    if last is None or not reached or not verified:     # a new database: there is nothing to compare yet
        db.set_state(conn, "checked_at", iso_utc(now))
        return
    waited = now - db.parse_utc(last)
    if waited < CHECK_EVERY or waited < CHECK_ANYWAY and not off_hours(now):
        return
    since = max(now - timedelta(days=CHECK_DAYS), _midnight_utc(date.fromisoformat(verified), settings))
    tickets = []
    for t in client.list_tickets_updated_since(since, stats=True):
        if db.parse_utc(t["updated_at"]) >= db.parse_utc(reached):      # from here on it is for the next update
            break
        tickets.append(t)
    found = []
    for i in range(0, len(tickets), BATCH):
        with db.transaction(conn):
            found += db.read_again_if_different(conn, tickets[i:i + BATCH])
            db.upsert_tickets(conn, tickets[i:i + BATCH], settings.tz)
    db.set_state(conn, "checked_at", iso_utc(now))
    added = conn.changes["replies_added"]
    if found:
        log.info("Nightly check: reading again %s", ", ".join(map(str, found)))
        sync_conversations(conn, client, settings, leave=leave)
    log.info("Nightly check: %d tickets of the last %d days compared, %d read again, %d missing replies found",
             len(tickets), CHECK_DAYS, len(found), conn.changes["replies_added"] - added)


def _save_quota(conn: sqlite3.Connection, snap: dict, importing: bool = False) -> None:
    """Server and import take turns here: the newest reading stays, and each has its own pause, because the import stops
    before. Otherwise the page would jump between the two."""
    own = {key: snap[key] for key in ("paused_until", "refused", "slow_interval", "sync_part")}
    with db.transaction(conn):
        saved = {"import": None, **dict.fromkeys(own), **json.loads(db.get_state(conn, "api_quota") or "{}")}
        if (snap["observed_at"] or "") >= (saved.get("observed_at") or ""):
            old, new = ([q.get("total"), q.get("window_seconds")] for q in (saved, snap))
            if all(old + new) and old != new:   # nobody tells us: another plan, or the change from hours to minutes
                log.warning("Freshdesk changed the API limit: from %d requests every %d seconds to %d every %d", *old, *new)
                saved["changed"] = {"total": old[0], "window_seconds": old[1], "at": snap["observed_at"]}
            saved.update({key: value for key, value in snap.items() if key not in own})
        saved.update({"import": own} if importing else own)
        db.set_state(conn, "api_quota", json.dumps(saved))


def _quota_saver(settings: Settings, importing: bool):
    """Saves the API quota in the DB (the dashboard reads it), at most every 3s unless the state changes. It has its own
    connection: "Refresh agents" calls it from another thread, while the sync writes with the other one."""
    last = {"t": 0.0, "key": None}

    def save(snap: dict) -> None:
        key = (snap["paused_until"], snap["slow_interval"] is not None, snap["window_end"])
        now = time.monotonic()
        if key == last["key"] and now - last["t"] < 3:
            return
        last.update(t=now, key=key)
        with closing(db.connect(settings.db_path)) as conn:
            _save_quota(conn, snap, importing)

    return save


def _off_hours(settings: Settings) -> Callable[[datetime], bool]:
    """Off hours: outside WORK_HOURS and on non-working days, including the Calendar exceptions. It has its own connection
    because it outlives the sync: "Refresh agents" follows the same rule."""
    start, end = settings.work_hours

    def check(now: datetime) -> bool:
        local = now.astimezone(settings.tz)
        if (local.hour - start) % 24 >= ((end - start) % 24 or 24):     # 0-24 = the whole day
            return True
        day = (local - timedelta(hours=start)).date()   # with 22-6, the hours after midnight belong to the day before
        with closing(db.connect(settings.db_path)) as conn:
            return not workdays.is_workday(day, workdays.day_kinds(conn, day, day, settings))

    return check


def run_sync(settings: Settings, since: datetime | None = None, force_agents: bool = False,
             all_conversations: bool = False, progress: Progress | None = None,
             wait_for_quota: bool = False, changes: Counter[str] | None = None) -> int:
    """One full sync cycle; records the outcome in sync_state.

    With `wait_for_quota` (backfill) it waits for the next window when the quota reaches the reserve;
    otherwise (server) it stops the cycle and tries again in the next one. The reserve is the same for both, but
    the backfill stops SYNC_PERCENT before it. The backfill reads from the oldest ticket, the server from the most recent and,
    while there is a backfill, only those updated today: the others would use up the part left for the updates.
    `changes` counts the tickets and replies added, updated and removed."""
    beside_import = not wait_for_quota and backfill_job.locked(settings)
    speed = IMPORT_SPEED if wait_for_quota else 1 - IMPORT_SPEED if beside_import else 1
    per_minute = settings.max_requests_per_minute
    # at least 2, one every 30 seconds: beyond `max_block` the server gives up at every cycle, and would never finish one
    limiter.configure(max(min(2, per_minute), per_minute * speed), settings.quota_reserve_percent, settings.quota_reserve_off_hours,
                      max_block=float("inf") if wait_for_quota else 30.0)
    limiter.off_hours = _off_hours(settings)
    limiter.sync_percent = SYNC_PERCENT if wait_for_quota else 0

    def leave() -> Callable[[], bool]:
        """When the server leaves a queue for the next cycle: after SYNC_SECONDS, because with little quota each reading waits
        and 300 of them would leave the page without new tickets for half an hour; and as soon as an import starts, because
        this cycle still has all the requests per minute and the whole queue for itself."""
        began = time.monotonic()
        return lambda: not wait_for_quota and (time.monotonic() - began > settings.sync_seconds
                                               or not beside_import and backfill_job.locked(settings))

    with _lock:
        conn = db.connect(settings.db_path)
        if changes is not None:
            conn.changes = changes
        limiter.on_change = _quota_saver(settings, wait_for_quota)
        try:
            with FreshdeskClient(settings.domain, settings.api_key) as client:
                read_since = _midnight_utc(_utcnow().astimezone(settings.tz).date(), settings).timestamp() if beside_import else 0
                check_scope(conn, client)
                n = sync_tickets(conn, client, settings, since, progress)
                # after the tickets: when quota is low each cycle makes only one request, and the tickets need it
                sync_agents(conn, client, settings, force=force_agents)
                if progress:
                    progress("tickets_done", n, n, None)
                try:
                    sync_open(conn, client, settings)
                except FreshdeskError as e:
                    if (e.status or 0) < 500:
                        raise
                    log.warning("Open tickets not checked, trying again in 30 minutes: %s", e)
                    db.set_state(conn, "overdue_synced_at", db._now())
                sync_status_dates(conn, client, settings, read_since, leave())
                conv_total = db.conversations_backlog(conn)
                conv_done = 0

                def conv_step(updated_at: str | None) -> None:
                    nonlocal conv_done
                    conv_done += 1
                    progress("conversations", conv_done, conv_total, updated_at)  # pyright: ignore[reportOptionalCall]: used only with `progress`

                step = conv_step if progress else None
                if progress:
                    progress("conversations", 0, conv_total, None)
                while sync_conversations(conn, client, settings, progress=step,
                                         oldest_first=all_conversations, since=read_since,
                                         leave=leave()) and all_conversations:
                    pass
                _settle_complete_since(conn)
                if not wait_for_quota and not beside_import and not db.conversations_backlog(conn):
                    nightly_check(conn, client, settings, _off_hours(settings), leave())
                db.ensure_placeholder_agents(conn)
            with db.transaction(conn):
                db.set_state(conn, "last_sync_at", db._now())
                db.set_state(conn, "last_sync_ok", "1")
                db.set_state(conn, "last_error", None)
            if not progress:
                log.info("Sync completed: %d tickets updated", n)
            return n
        except QuotaPaused as e:  # not an error: it resumes by itself in the next window
            log.debug("%s", e)
            return 0
        except StopRequested:  # the user asked for it: not an error
            raise
        except Exception as e:  # record the error to show it in the UI
            conn.rollback()  # first: set_state would also save a half-done write
            db.set_state(conn, "last_sync_ok", "0")
            db.set_state(conn, "last_error", f"{type(e).__name__}: {e}")
            raise
        finally:
            conn.rollback()  # never save an interrupted write halfway
            limiter.on_change = None
            _save_quota(conn, limiter.snapshot(), wait_for_quota)
            conn.close()
