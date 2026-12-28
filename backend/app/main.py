"""FastAPI: background sync + JSON API + web page."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from contextlib import asynccontextmanager, closing
from contextvars import ContextVar
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache, wraps

from typing import Annotated, AsyncIterator, Literal
from urllib.parse import urlsplit
from zoneinfo import available_timezones

import httpx
from anyio import CapacityLimiter, to_thread
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import VERSION, auth, backfill_job, db, secret, stats, workdays
from .config import EDITABLE, PROJECT_DIR, Settings, from_saved, get_settings, load_settings, read_saved
from .errors import ApiError
from .logging_setup import apply_logging, setup_logging
from .freshdesk import PARTIAL, FreshdeskClient, FreshdeskError, QuotaPaused, StopRequested, check_key, iso_utc, limiter
from .sync import KEY_CANNOT_READ, KEY_SEES_PART, first_complete_day, run_sync, sync_agents

# In a trial image also where it comes from, such as "0.5.1 main 827acdf": the checks on GitHub write it in the image
SHOWN_VERSION = f"{VERSION} {os.getenv('PREVIEW', '')}".strip()
settings = load_settings()
setup_logging(settings)
log = logging.getLogger("app")
_syncing = False
_saving = threading.Lock()  # one change of settings at a time, and never while a sync or an import is starting


def _backfill_at_startup(from_: str) -> None:
    try:
        _start_backfill(from_)
    except Exception as e:  # the app works anyway
        log.error("History import not started: %s", getattr(e, "message", e))


def _sync_once(agents: bool) -> Settings:
    """Returns the settings it used."""
    global _syncing
    with _saving:   # a change of domain either sees that a sync has started, or is already in `settings`
        used, _syncing = settings, settings.configured
    try:
        if used.configured:
            run_sync(used, force_agents=agents)
    except StopRequested:
        raise
    except Exception as e:
        log.error("Sync failed: %s", e)
    finally:
        _syncing = False
    return used


async def _sync_loop(backfill_from: str | None = None) -> None:
    changed = False
    while True:
        began = time.monotonic()    # a cycle spent reading the queue is followed at once by the next
        try:
            used = await asyncio.to_thread(_sync_once, changed)
        except StopRequested:
            return
        if backfill_from:
            await asyncio.to_thread(_backfill_at_startup, backfill_from)
            backfill_from = None
        while time.monotonic() - began < used.sync_seconds and settings is used:  # changed from the page: they apply at once
            await asyncio.sleep(1)
        changed = settings is not used  # if it happened during the sync, the agents were read with the previous ones


HEALTH_SECONDS = 10
_db_read_at = float("-inf")  # time.monotonic() of the last successful read


def _check_database() -> None:
    global _db_read_at
    try:
        with _conn() as conn:
            db.get_state(conn, "last_sync_at")
        _db_read_at = time.monotonic()
    except Exception as e:
        log.error("Health check: the database cannot be read: %s", e)


async def _health_loop() -> None:
    while True:
        await asyncio.to_thread(_check_database)
        await asyncio.sleep(HEALTH_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    with _conn() as conn:  # creates the DB if missing
        db.set_bots(conn, settings.bot_agent_ids)
        empty = db.get_state(conn, "tickets_updated_since") is None
        auth.prepare_first_admin(conn)
    log.info("Starting Support Tide %s: domain=%s.freshdesk.com, DB=%s, sync every %ss", SHOWN_VERSION,
             settings.domain or "?", settings.db_path, settings.sync_seconds)
    if not settings.configured:
        log.warning("Freshdesk is not configured: enter the domain and API key in the Settings page, or in .env")
    if settings.saved:
        log.info("Taken from the Settings page instead of .env: %s", ", ".join(settings.saved))
    limiter.stop_requested = False
    backfill_from = os.getenv("BACKFILL_FROM")  # from ./run.sh --backfill
    if backfill_from and not empty:
        _backfill_at_startup(backfill_from)
        backfill_from = None
    # with an empty DB the import waits for the first sync: together they would download the same tickets twice
    task = asyncio.create_task(_sync_loop(backfill_from))
    health = asyncio.create_task(_health_loop())
    yield
    health.cancel()
    limiter.stop_requested = True  # the loop runs in a thread: canceling the task does not stop it
    task.cancel()
    await asyncio.to_thread(backfill_job.stop, 8)  # Docker allows 10 seconds before killing everything


def _authorize(request: Request) -> None:
    """Applies to every API, including those added in the future: without a session you can only sign in and ask
    if the app is healthy, and everything that is not a read is for administrators only, except your own account."""
    path = request.scope["route"].path
    if path in ("/api/login", "/api/health"):
        return
    with _conn() as conn:
        user = auth.current_user(conn, request)
    if user is None:
        raise ApiError(401, "session_expired", "Session expired: sign in again")
    if user["must_change"] and path not in ("/api/me", "/api/me/password", "/api/logout"):
        raise ApiError(403, "must_change_password", "Change the temporary password first")
    own = path == "/api/logout" or path.startswith("/api/me/")
    if not user["admin"] and not own and (request.method != "GET" or path.startswith(("/api/users", "/api/settings"))):
        raise ApiError(403, "admin_only", "Only an administrator can do this")
    if request.method != "GET":
        log.info("%s: %s %s", user["name"], request.method, request.url.path)
    request.state.user = user


# no /docs: it loads scripts from a CDN, which the Content-Security-Policy blocks. Nor /openapi.json, which would stay public
# max_body_size: the body is read into memory before asking who sends it
app = FastAPI(title="Support Tide", lifespan=lifespan, openapi_url=None, dependencies=[Depends(_authorize)], max_body_size=64 * 1024)
# before security_headers, which sends every answer in pieces: outside it the small ones would be compressed too
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=4)
# another site can point its own name to 127.0.0.1 (DNS rebinding): only known names get an answer
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", *settings.allowed_hosts])

SECURITY_HEADERS = {
    # 'unsafe-inline' only for the `style` of an element: the chart tooltips need it
    "Content-Security-Policy": "default-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; "
                               "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-cache",  # the browser checks again: no old page after an update
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # confidential data: it does not stay in the browser after signing out
    elif request.url.path.startswith("/assets/") and response.status_code < 400:
        response.headers["Cache-Control"] = "max-age=31536000, immutable"  # their name changes with the content
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError):
    # without the received value: if it has invalid characters, sending it back would make the response fail
    return JSONResponse({"detail": [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]}, 422)


Id = Annotated[int, Field(ge=0, lt=2**63)]  # a larger number does not fit in SQLite


def _conn():
    return closing(db.connect(settings.db_path))


_few = CapacityLimiter(2)
_turns = defaultdict(lambda: CapacityLimiter(2))
_arrived = ContextVar("_arrived")


async def _own_turn(request: Request):
    _arrived.set(time.monotonic())
    async with _turns[request.state.user["id"]]:
        yield

# For the requests that calculate a lot: two at a time for each user, so whoever sends many of them only makes their own wait
HEAVY = [Depends(_own_turn, scope="function")]


def shared(calculate):
    """Equal requests share one calculation, and only two run at once: SQLite and Python make those running together wait for
    each other, so 20 at once took 45 seconds instead of one. The answer stays good until the data changes, whichever process
    wrote it, or for whoever asked before it was calculated, even if they were still waiting for their turn. At most a minute,
    because of "now". Never on an answer that depends on who asks. It needs HEAVY too."""
    lane, answers = CapacityLimiter(1), {}
    watcher = lru_cache(maxsize=1)(db.connect)  # stays open: data_version tells one connection what the others have written

    @wraps(calculate)
    async def answer(**params):
        key, asked = tuple(params.values()), _arrived.get()

        def run() -> Response:
            version = watcher(settings.db_path).execute("PRAGMA data_version").fetchone()[0], time.time() // 60, settings
            saved = answers.pop(key, None)
            if not saved or saved[0] != version and saved[1] < asked:
                saved = version, time.monotonic(), JSONResponse(calculate(**params)).body
            answers[key] = saved
            if len(answers) > 20:
                del answers[next(iter(answers))]  # the one nobody has asked for the longest
            return Response(saved[2], media_type="application/json")
        async with lane:
            return await to_thread.run_sync(run, limiter=_few)
    return answer


def _parse_agents(agents: str | None) -> list[int]:
    if not agents:
        return []
    try:
        ids = list(dict.fromkeys(int(x) for x in agents.split(",") if x.strip()))
    except ValueError:
        raise HTTPException(400, "Invalid agents parameter: use numeric ids separated by commas")
    if len(ids) > 100:
        raise HTTPException(400, "Too many agents: 100 at most")
    return ids


def _only(rows: list, ids: list[int], key: str = "responder_id") -> list:
    """The rows of the requested agents; no ids = everyone."""
    return [r for r in rows if r[key] in ids] if ids else rows


def _parse_range(from_: str | None, to: str | None) -> tuple[date, date]:
    today = datetime.now(settings.tz).date()
    end = _parse_day(to) if to else today
    start = _parse_day(from_) if from_ else end - timedelta(days=6)
    if start > end:
        raise ApiError(400, "date_order", "The start date is after the end date")
    if (end - start).days > 366 * 5:
        raise ApiError(400, "range_too_long", "Range too long (5 years at most)")
    return start, end


def _check_granularity(g: str) -> stats.Granularity:
    if g not in ("day", "week", "month"):
        raise HTTPException(400, "granularity must be day, week or month")
    return g


def _average_from(conn, start: date, end: date) -> date:
    """The day of the period from which averages are computed: the first with verified data, because work may be missing before it
    and would lower them. If the period has none, all of it is used: the page warns that the numbers may be low."""
    since = db.complete_since(conn)
    return max(start, date.fromisoformat(since)) if since and since <= end.isoformat() else start


def _name(names: dict[int, str], agent_id: int) -> str:
    return names.get(agent_id, f"Agent {agent_id}")


def _ticket_url(ticket_id: int) -> str:
    return f"{settings.ticket_base_url}/a/tickets/{ticket_id}"


# --- API -------------------------------------------------------------------
@app.get("/api/health")
async def api_health():
    """Open to everyone, so it only looks at a time in memory: however many requests arrive, none reaches the database."""
    if time.monotonic() - _db_read_at > 3 * HEALTH_SECONDS:
        raise HTTPException(503, "The database cannot be read")
    return {"status": "ok"}


# From here on they all require a session, except the sign-in: see _authorize
@app.get("/api/agents")
def api_agents():
    with _conn() as conn:
        return db.list_agents(conn)


def _api_quota(conn) -> dict | None:
    """Last API quota read from Freshdesk (by the server or the backfill), brought up to now."""
    raw = db.get_state(conn, "api_quota")
    if not raw:
        return None
    try:
        q = json.loads(raw)
    except ValueError:
        return None
    if not q.get("total"):
        return None
    q.setdefault("stop", q["reserve"])      # saved before 0.5.2: until the next reading
    now = datetime.now(timezone.utc)
    end = q.get("window_end")
    if end and datetime.fromisoformat(end) <= now:     # window over: the quota is full again
        q.update(remaining=q["total"], window_end=None, slow_interval=None, stale=True,
                 reserve=int(q["total"] * q["reserve_percent"] / 100))  # off hours it was lower
        if q.get("import"):
            q["import"]["slow_interval"] = None
    for who in (q, q.get("import") or {}):      # the server and the import, which stops before
        paused = who.get("paused_until")
        if paused and datetime.fromisoformat(paused) <= now:
            who["paused_until"] = None
    return q


@app.get("/api/status")
def api_status(request: Request):
    admin = request.state.user["admin"]
    with _conn() as conn:
        error, agents_error = db.get_state(conn, "last_error"), db.get_state(conn, "agents_error")
        if error and not admin:     # the technical details may contain addresses and names: the page only needs to know that it failed
            error = next((known for known in ("Freshdesk 401", KEY_CANNOT_READ, KEY_SEES_PART) if known in error), "")
        return {
            "version": SHOWN_VERSION,
            "configured": settings.configured,
            "syncing": _syncing,
            "last_sync_at": db.get_state(conn, "last_sync_at"),
            "last_sync_ok": db.get_state(conn, "last_sync_ok") == "1",
            "last_error": error,
            "agents_error": agents_error if admin else None,
            "agents_without_name": db.placeholder_agent_ids(conn),
            "timezone": settings.timezone,
            "complete_since": db.complete_since(conn),
            "conversations_backlog": db.conversations_backlog(conn),
            "api_quota": _api_quota(conn),
            "backfill": backfill_job.state(settings) if admin else None,
            "backfill_earliest": first_complete_day(settings).isoformat(),
        }




def _check_metric(m: str) -> str:
    if m not in stats.METRICS:
        raise HTTPException(400, "metric must be taken, old, worked or replies")
    return m


@app.get("/api/today", dependencies=HEAVY)
@shared
def api_today(agents: str | None = None, day: str | None = Query(None, alias="date")):
    """One day, hour by hour. `series`: the first touches of each agent asked for, or of everyone who worked."""
    ids = _parse_agents(agents)
    now = datetime.now(settings.tz)
    d = _parse_day(day) if day else now.date()
    if d > now.date():
        raise ApiError(400, "future_date", "The date is in the future")
    hour = now.hour if d == now.date() else 23
    with _conn() as conn:
        taken, old = (_only(db.metric_hourly_rows(conn, m, d), ids) for m in ("taken", "old"))
        created = stats.hourly_series(_only(db.hourly_rows(conn, d), ids), hour)
        typical = _typical_together(conn, d, ids)
    first = stats.metric_hourly(taken, "taken", ids or sorted({r["responder_id"] for r in taken + old}), hour)
    return {
        "date": d.isoformat(),
        "current_hour": hour,
        "taken": first["all"],
        "old": stats.metric_hourly(old, "old", [], hour)["all"],
        "series": first["series"],
        "created": created["all"],
        "unassigned": {"total": created["unassigned"]["total"]},
        "typical": typical,
    }


def _history(ids: list[int], start: date, end: date, granularity: stats.Granularity, metric: str, only: list[int] = []) -> dict:
    """ids: agents to list in `series`; only: count just these in the totals too."""
    with _conn() as conn:
        names = db.agent_names(conn)
        worked = _only(db.metric_daily_rows(conn, metric, start, end), only)
        opened = _only(db.daily_rows(conn, start, end), only)
        kinds = workdays.day_kinds(conn, start, end, settings)
        average_from = _average_from(conn, start, end)
    mh, ch = (stats.history_series(rows, start, end, granularity) for rows in (worked, opened))
    days = stats.days_in_range(start, end)
    work = workdays.workdays_in_range(start, end, kinds)
    average_days = workdays.workdays_in_range(average_from, end, kinds)
    zeros = [0] * len(mh["periods"])

    def avg(rows: list) -> float | None:
        # average per working day: the total also includes weekends and public holidays
        total = sum(r["n"] for r in rows if r["day"] >= average_from.isoformat())
        return round(total / average_days, 2) if average_days else None

    def agent_entry(a: int, values: list[int]) -> dict:
        return {"agent_id": a, "name": _name(names, a), "values": values, "total": sum(values)}

    return {
        "periods": mh["periods"], "days": days, "workdays": work,
        "series": [agent_entry(a, mh["by_agent"].get(a, zeros)) for a in ids],
        "all": {"values": mh["total"], "total": sum(mh["total"]), "daily_avg": avg(worked)},
        "created": {"values": ch["total"], "total": sum(ch["total"]), "daily_avg": avg(opened)},
        "unassigned": {"values": ch["unassigned"], "total": sum(ch["unassigned"])},
    }


@app.get("/api/global", dependencies=HEAVY)
@shared
def api_global(from_: str | None = Query(None, alias="from"), to: str | None = None,
               granularity: str = "day", metric: str = "taken", agents: str | None = None):
    start, end = _parse_range(from_, to)
    g, m = _check_granularity(granularity), _check_metric(metric)
    h = _history([], start, end, g, m, _parse_agents(agents))
    return {
        "from": start.isoformat(), "to": end.isoformat(), "granularity": g, "metric": m,
        "days": h["days"], "workdays": h["workdays"], "periods": h["periods"],
        "all": h["all"],
        "daily_avg": h["all"]["daily_avg"],
        "created": h["created"], "unassigned": h["unassigned"],
    }


# --- agents' work: new, old, handovers ------------------------------------------
def _full_days(conn, before: date) -> tuple[date, date, set[str]]:
    """Where the typical day is looked for: the 120 days before `before`, and among them the full working days with complete data."""
    start = before - timedelta(days=120)
    since = db.complete_since(conn)
    if since:
        start = max(start, date.fromisoformat(since))
    end = before - timedelta(days=1)
    kinds = workdays.day_kinds(conn, start, end, settings)
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    return start, end, {d.isoformat() for d in days if workdays.weight(d, kinds) == 1}


def _typical(conn, before: date) -> dict[int, float]:
    """Typical day of each agent."""
    start, end, full = _full_days(conn, before)
    return stats.typical_days(db.metric_daily_rows(conn, "worked", start, end), full)


def _typical_together(conn, before: date, ids: list[int]) -> dict:
    """Typical day of the agents together (no ids = everyone). It is not the sum of theirs: they are rarely all there."""
    start, end, full = _full_days(conn, before)

    def typical(rows) -> float | None:
        totals = Counter()
        for r in rows:
            totals[r["day"]] += r["n"]
        return stats.typical_days(({"day": d, "responder_id": 0, "n": n} for d, n in totals.items()), full).get(0)

    return {"worked": typical(_only(db.metric_daily_rows(conn, "worked", start, end), ids)),
            # those just created often have no agent yet: for the selected ones alone they would always look few
            "created": None if ids else typical(db.daily_rows(conn, start, end))}


@app.get("/api/work", dependencies=HEAVY)
@shared
def api_work(from_: str | None = Query(None, alias="from"), to: str | None = None, granularity: str = "day",
             agents: str | None = None):
    start, end = _parse_range(from_, to)
    g, ids = _check_granularity(granularity), _parse_agents(agents)
    with _conn() as conn:
        names = db.agent_names(conn)
        rows, colleagues = (_only(f(conn, start, end), ids, "agent_id") for f in (db.work_by_day, db.colleagues))
        average_from = _average_from(conn, start, end)
        typical = _typical(conn, end)
        kinds = workdays.day_kinds(conn, start, end, settings)
    w = stats.work_summary(rows, colleagues, start, end, g)
    found = [{"agent_id": a, "name": _name(names, a), **v, "typical": typical.get(a),
               "colleagues": sorted(({"agent_id": c, "name": _name(names, c), **n} for c, n in v["colleagues"].items()),
                                    key=lambda c: c["taken"] + c["support"], reverse=True)}
              for a, v in w["agents"].items()]
    return {
        "from": start.isoformat(), "to": end.isoformat(), "granularity": g,
        "days": stats.days_in_range(start, end), "workdays": workdays.workdays_in_range(start, end, kinds),
        "periods": w["periods"],
        "agents": sorted(found, key=lambda a: a["worked"], reverse=True),
        "total": w["total"],
        "typical": typical,  # also of those with no activity in the period
        # the tickets worked that daily averages are based on: verified data only
        "average": {"from": average_from.isoformat(), "workdays": workdays.workdays_in_range(average_from, end, kinds),
                    "worked": stats.total_by_agent(r for r in rows if r["day"] >= average_from.isoformat())},
    }


@app.get("/api/work/tickets", dependencies=HEAVY)
@shared
def api_work_tickets(agent: Id, from_: str | None = Query(None, alias="from"), to: str | None = None):
    start, end = _parse_range(from_, to)
    with _conn() as conn:
        names = db.agent_names(conn)
        rows = db.work_rows(conn, start, end, agent)
    return {
        "from": start.isoformat(), "to": end.isoformat(), "agent_id": agent, "name": _name(names, agent),
        "tickets": [{
            "day": r["day"], "ticket_id": r["ticket_id"], "url": _ticket_url(r["ticket_id"]),
            "subject": r["subject"] or f"Ticket #{r['ticket_id']}",
            "kind": "new" if r["is_new"] else "old", "tag": (tag := stats.work_tag(r)),
            "colleague_name": _name(names, r["colleague_id"]) if tag else None,
            "created_at": r["created_at_utc"], "age_days": stats.age_days(r), "replies": r["replies"],
            "reopened": bool(r["reopened"]) and not r["is_new"],
            "status": r["status"],
        } for r in rows],
    }


@app.get("/api/work/long", dependencies=HEAVY)
@shared
def api_long_tickets(from_: str | None = Query(None, alias="from"), to: str | None = None, agents: str | None = None):
    start, end = _parse_range(from_, to)
    ids = _parse_agents(agents)
    with _conn() as conn:
        names = db.agent_names(conn)
        rows = db.long_tickets(conn, start, end, stats.LONG_DAYS, ids)
    tickets = {}
    for r in rows:
        t = tickets.setdefault(r["ticket_id"], {
            "ticket_id": r["ticket_id"], "url": _ticket_url(r["ticket_id"]),
            "subject": r["subject"] or f"Ticket #{r['ticket_id']}", "days": r["days"],
            "status": r["status"], "agents": []})
        t["agents"].append({"agent_id": r["agent_id"], "name": _name(names, r["agent_id"]), "days": r["agent_days"]})
    return {"from": start.isoformat(), "to": end.isoformat(), "min_days": stats.LONG_DAYS, "tickets": list(tickets.values())}


@app.get("/api/handovers", dependencies=HEAVY)
@shared
def api_handovers(from_: str | None = Query(None, alias="from"), to: str | None = None):
    """Who tickets are handed over to: recorded changes of assignee and, for the days before recording started,
    an estimate from the tickets a colleague had already replied to."""
    start, end = _parse_range(from_, to)
    with _conn() as conn:
        names = db.agent_names(conn)
        since = db.get_state(conn, "assignments_since")
        midnight = lambda d: datetime(d.year, d.month, d.day, tzinfo=settings.tz)
        recorded = db.handovers(conn, midnight(start), midnight(end + timedelta(days=1)))
        guessed = db.estimated_handovers(conn, start, min(end, db.parse_utc(since).astimezone(settings.tz).date()))  # pyright: ignore[reportArgumentType]: there since the database was created
    found = [(db.parse_utc(r["changed_at_utc"]).astimezone(settings.tz).date().isoformat(), r["from_id"], r["to_id"],
              r["ticket_id"], r["subject"], False) for r in recorded]
    found += [(*r.values(), True) for r in guessed]
    tickets, receivers = [], {}
    for day, from_id, to_id, ticket_id, subject, estimated in sorted(found, reverse=True, key=lambda f: f[0]):
        tickets.append({"ticket_id": ticket_id, "url": _ticket_url(ticket_id),
                        "subject": subject or f"Ticket #{ticket_id}", "day": day,
                        "from_id": from_id, "from_name": _name(names, from_id),
                        "to_id": to_id, "to_name": _name(names, to_id), "estimated": estimated})
        givers = receivers.setdefault(to_id, {})
        givers[from_id] = givers.get(from_id, 0) + 1
    return {
        "from": start.isoformat(), "to": end.isoformat(), "recorded_since": since,
        "receivers": sorted(({"agent_id": a, "name": _name(names, a), "total": sum(givers.values()),
                              "from": sorted(({"agent_id": g, "name": _name(names, g), "n": n}
                                              for g, n in givers.items()), key=lambda g: g["n"], reverse=True)}
                             for a, givers in receivers.items()), key=lambda a: a["total"], reverse=True),
        "tickets": tickets,
    }


@app.get("/api/heatmap", dependencies=HEAVY)
@shared
def api_heatmap(from_: str | None = Query(None, alias="from"), to: str | None = None,
                metric: str = "taken", agents: str | None = None):
    start, end = _parse_range(from_, to)
    m = metric if metric == "created" else _check_metric(metric)
    ids = _parse_agents(agents)
    with _conn() as conn:
        rows = db.heatmap_by_day(conn, m, start, end, ids)
        average_from = _average_from(conn, start, end)

    def counts(first: date) -> dict:
        values, weekday_days = [[0] * 24 for _ in range(7)], [0] * 7
        for r in rows:
            if r["day"] >= first.isoformat():
                values[date.fromisoformat(r["day"]).weekday()][r["hour"]] += r["n"]
        for i in range(stats.days_in_range(first, end)):
            weekday_days[(first.weekday() + i) % 7] += 1
        return {"weekday_days": weekday_days, "values": values}

    return {"from": start.isoformat(), "to": end.isoformat(), "metric": m, **counts(start),
            "average": counts(average_from)}  # what averages are based on: verified data only


DUE_SOON = timedelta(days=3)
REOPEN_MARGIN = timedelta(minutes=5)  # the message that reopens a ticket arrives shortly before the status change


@app.get("/api/waiting", dependencies=HEAVY)
@shared
def api_waiting():
    """Waiting customers: open tickets where the customer had the last word. The bot and internal notes do not
    count as a reply."""
    now = datetime.now(timezone.utc)
    now_iso, soon_iso = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (now, now + DUE_SOON))
    tickets, answered = [], 0
    with _conn() as conn:
        names = db.agent_names(conn)
        rows = db.open_tickets(conn)
        oldest = min((r["created_at_utc"] for r in rows), default=now_iso)
        kinds = workdays.day_kinds(conn, db.parse_utc(oldest).astimezone(settings.tz).date(), now.astimezone(settings.tz).date(), settings)
        for r in rows:
            messages = json.loads(r["unanswered"])
            if r["last_reply"] is None:
                messages.insert(0, r["created_at_utc"])  # the opening is the first message
            elif r["to_read"] and not messages:  # updated after the last read: the customer may have written
                messages = [r["updated_at_utc"]]
            if not messages:
                answered += 1
                continue
            since = messages[0]
            if r["status_since"]:  # while pending or closed it was the customer's turn: start from when they reopened it
                reopened = iso_utc(db.parse_utc(r["status_since"]) - REOPEN_MARGIN)
                since = next((m for m in messages if m >= reopened), messages[-1])
            reminders = sum(m > since for m in messages)
            never = r["last_reply"] is None and since == r["created_at_utc"]
            due = min((d for d in (r["due_by_utc"], r["fr_due_by_utc"] if never else None) if d), default=None)
            note = json.loads(r["last_note"]) if r["last_note"] else None
            agent = r["responder_id"]
            tickets.append({
                "id": r["id"], "url": _ticket_url(r["id"]), "subject": r["subject"] or f"Ticket #{r['id']}",
                "agent_id": agent, "agent_name": _name(names, agent) if agent is not None else None,
                "priority": r["priority"],
                "created_at": r["created_at_utc"], "waiting_since": since,
                "waiting_days": round(workdays.elapsed_workdays(db.parse_utc(since), now, settings.tz, kinds), 2),
                "reminders": reminders, "never_answered": never,
                "uncertain": bool(r["to_read"]),
                "due_by": due,
                "due_state": None if due is None else "overdue" if due < now_iso else "soon" if due < soon_iso else "ok",
                "last_note": {"agent_name": _name(names, note[0]), "at": note[1]} if note and note[1] > since else None,
            })
        refreshed, over_limit = db.get_state(conn, "last_sync_at"), db.get_state(conn, "open_over_limit")
    tickets.sort(key=lambda t: t["waiting_since"])
    return {"refreshed_at": refreshed, "over_limit": int(over_limit) if over_limit else None, "answered_open": answered, "tickets": tickets}


# --- groups of agents: written ONLY to the local database ---------------------
class GroupIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    ids: list[Id] | None = Field(None, max_length=8)


def _same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Origin not allowed")


def _json_write_guard(request: Request) -> None:
    """Writes (local DB only) accept only JSON from the page itself:
    another site open in the browser cannot change the groups."""
    _same_origin(request)
    if not request.headers.get("content-type", "").startswith("application/json"):
        raise HTTPException(415, "Invalid request: application/json is required")


def _delete_guard(request: Request) -> None:
    _same_origin(request)
    if request.headers.get("x-requested-with") != "support-tide":
        raise HTTPException(403, "Invalid request")


def _clean_group(body: GroupIn, partial: bool) -> tuple[str | None, list[int] | None]:
    name = body.name.strip() if body.name is not None else None
    if name == "" or (not partial and name is None):
        raise ApiError(422, "group_name_required", "The group needs a name")
    ids = list(dict.fromkeys(body.ids)) if body.ids is not None else None
    if (ids is not None and not ids) or (not partial and ids is None):
        raise ApiError(422, "group_empty", "The group must have at least one agent")
    return name, ids


@app.get("/api/groups")
def api_groups():
    with _conn() as conn:
        return db.list_groups(conn)


@app.post("/api/groups", status_code=201, dependencies=[Depends(_json_write_guard)])
def api_group_create(body: GroupIn):
    name, ids = _clean_group(body, partial=False)
    with _conn() as conn, db.transaction(conn):
        try:
            g = db.create_group(conn, name, ids)  # pyright: ignore[reportArgumentType]: not partial, both are there
        except db.GroupNameTaken:
            raise ApiError(409, "group_exists", f'There is already a group "{name}"', name=name)  # pyright: ignore[reportArgumentType]: only a name can be taken
    log.info("Group created (local DB): %s, %d agents", g["name"], len(g["ids"]))
    return g


@app.put("/api/groups/{group_id}", dependencies=[Depends(_json_write_guard)])
def api_group_update(group_id: Id, body: GroupIn):
    name, ids = _clean_group(body, partial=True)
    with _conn() as conn:
        try:
            g = db.update_group(conn, group_id, name, ids)
        except db.GroupNameTaken:
            raise ApiError(409, "group_exists", f'There is already a group "{name}"', name=name)  # pyright: ignore[reportArgumentType]: only a name can be taken
    if g is None:
        raise ApiError(404, "group_not_found", "Group not found")
    log.info("Group updated (local DB): %s", g["name"])
    return g


@app.delete("/api/groups/{group_id}", status_code=204, dependencies=[Depends(_delete_guard)])
def api_group_delete(group_id: Id):
    with _conn() as conn:
        if not db.delete_group(conn, group_id):
            raise ApiError(404, "group_not_found", "Group not found")
    log.info("Group %s deleted (local DB)", group_id)
    return Response(status_code=204)


# --- working calendar (exceptions only in the local DB) --------------------------
class CalendarIn(BaseModel):
    kind: str
    note: str | None = Field(None, max_length=80)


def _parse_day(day: str) -> date:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        raise ApiError(400, "invalid_date", "Invalid date: use the format YYYY-MM-DD")
    if not 2000 <= d.year <= 2100:
        raise ApiError(400, "year_out_of_range", "Year out of range (2000-2100)")
    return d


@app.get("/api/calendar")
def api_calendar(year: int | None = None):
    year = year or datetime.now(settings.tz).year
    if not 2000 <= year <= 2100:
        raise ApiError(400, "year_out_of_range", "Year out of range (2000-2100)")
    start, end = date(year, 1, 1), date(year, 12, 31)
    with _conn() as conn:
        overrides = db.list_overrides(conn, start, end)
        kinds = workdays.day_kinds(conn, start, end, settings)
    days = []
    months: list[float] = [0] * 12
    d = start
    while d <= end:
        o = overrides.get(d)
        weight = workdays.weight(d, kinds)
        months[d.month - 1] += weight
        days.append({"day": d.isoformat(), "workday": weight > 0, "weight": weight, "reason": workdays.default_reason(d, settings),
                     "override": o["kind"] if o else None, "note": o["note"] if o else None})
        d += timedelta(days=1)
    return {"year": year, "holidays": settings.holidays, "days": days, "workdays_by_month": months, "workdays": sum(months)}


@app.put("/api/calendar/{day}", dependencies=[Depends(_json_write_guard)])
def api_calendar_set(day: str, body: CalendarIn):
    d = _parse_day(day)
    if body.kind not in workdays.KINDS:
        raise HTTPException(422, "kind must be work, half or closed")
    note = (body.note or "").strip() or None
    with _conn() as conn:
        db.set_override(conn, d, body.kind, note)
    log.info("Calendar (local DB): %s set to %s", d, body.kind)
    return {"day": d.isoformat(), "override": body.kind, "note": note,
            "workday": workdays.WEIGHTS[body.kind] > 0, "weight": workdays.WEIGHTS[body.kind], "reason": workdays.default_reason(d, settings)}


@app.delete("/api/calendar/{day}", status_code=204, dependencies=[Depends(_delete_guard)])
def api_calendar_reset(day: str):
    d = _parse_day(day)
    with _conn() as conn:
        db.delete_override(conn, d)  # idempotent: resetting a day already at its default is not an error
    log.info("Calendar (local DB): %s reset", d)
    return Response(status_code=204)


# --- history import: reads from Freshdesk, writes only to the local DB -----------
class BackfillIn(BaseModel):
    from_: str = Field(alias="from")


def _start_backfill(from_: str) -> None:
    day = _parse_day(from_)
    if not settings.configured:
        raise ApiError(409, "not_configured", "Freshdesk is not configured")
    if day > datetime.now(settings.tz).date():
        raise ApiError(400, "future_date", "The date is in the future")
    with _conn() as conn:
        since = db.complete_since(conn)
    if since and day.isoformat() >= since:
        raise ApiError(400, "already_verified", f"The data is already verified from {date.fromisoformat(since):%d/%m/%Y} on: choose an earlier day",
                       since=since)
    with _saving:   # the import reads the settings by itself: a change of domain must see that it has started
        started = backfill_job.start(settings, day)
    if not started:
        raise ApiError(409, "import_running", "An import is already running")


@app.post("/api/backfill", status_code=202, dependencies=[Depends(_json_write_guard)])
def api_backfill_start(body: BackfillIn):
    _start_backfill(body.from_)
    return backfill_job.state(settings)


@app.delete("/api/backfill", status_code=204, dependencies=[Depends(_delete_guard)])
def api_backfill_stop():
    # if it finished in the meantime that is fine: not an error
    if not backfill_job.stop() and (backfill_job.state(settings) or {}).get("running"):
        raise ApiError(409, "import_not_ours", "It cannot be stopped from here: it was started from a terminal, or the app has restarted since")
    return Response(status_code=204)


# --- settings: they win over .env and are saved only in the local DB ----------------
class ConnectionIn(BaseModel):
    """What is needed to read the agents."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # the domain ends up in the address the key is sent to: with other characters it could lead to another site
    FRESHDESK_DOMAIN: str | None = Field(None, pattern=r"^(https?://)?[A-Za-z0-9-]{1,63}(\.freshdesk\.com/?)?$")
    FRESHDESK_API_KEY: str | None = Field(None, pattern=r"^[!-~]{1,200}$")
    AGENT_SEARCH_TERMS: str | None = Field(None, max_length=500)


def _hours(text: str) -> str:
    workdays.parse_hours(text)
    return text


class SettingsIn(ConnectionIn):
    """Only the entries sent are changed; null = back to .env. Unknown ones, such as DB_PATH, are refused."""
    TIMEZONE: str | None = None
    HOLIDAYS: Literal["italy", "us", "england", "custom", "none"] | None = None
    WORKDAYS: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] | None = Field(None, min_length=1, max_length=7)
    WORK_HOURS: Annotated[str, Field(max_length=5), AfterValidator(_hours)] | None = None
    SYNC_SECONDS: int | None = Field(None, ge=30, le=3600)
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING"] | None = None
    MAX_REQUESTS_PER_MINUTE: int | None = Field(None, ge=1, le=1000)
    QUOTA_RESERVE_PERCENT: int | None = Field(None, ge=0, le=90)
    QUOTA_RESERVE_OFF_HOURS: int | None = Field(None, ge=0, le=90)
    # without https:// a ":" can only be before a port, or "javascript:..." would be accepted, and an "@" means an email address
    TICKET_BASE_URL: str | None = Field(None, max_length=200, pattern=r"^((https?://[^\s/?#]+|[^\s/?#:@]+(:[0-9]+)?)(/[^\s?#]*)?)?$")
    BOT_AGENT_IDS: list[Id] | None = Field(None, max_length=200)


def _with_connection(given: dict[str, str]) -> Settings:
    """The settings in use, with these entries in place of the saved ones."""
    new = get_settings({"FRESHDESK_DOMAIN": settings.domain, "FRESHDESK_API_KEY": settings.api_key,
                        "AGENT_SEARCH_TERMS": ",".join(settings.agent_search_terms), **given})
    return replace(settings, domain=new.domain, api_key=new.api_key, agent_search_terms=new.agent_search_terms)


def _editable(s: Settings) -> dict:
    """The API key never leaves the server: only whether there is one."""
    return {**{name: getattr(s, attr) for name, attr in EDITABLE.items()},
            "FRESHDESK_API_KEY": bool(s.api_key), "AGENT_SEARCH_TERMS": ", ".join(s.agent_search_terms),
            "WORK_HOURS": "{}-{}".format(*s.work_hours)}


def _locked(conn) -> set[str]:
    """Once tickets have been downloaded, another domain would mix two accounts, and another time zone would leave the days
    already computed in the previous one. A missing domain can always be entered, e.g. if only data/ was copied."""
    if not db.has_tickets(conn):
        return set()
    return {"TIMEZONE", "FRESHDESK_DOMAIN"} if settings.domain else {"TIMEZONE"}


@app.get("/api/settings")
def api_settings():
    with _conn() as conn:
        names, locked = db.agent_names(conn), sorted(_locked(conn))
    agents = [{"id": id, "name": _name(names, id)} for id in names.keys() | set(settings.bot_agent_ids)]
    return {"values": _editable(settings), "defaults": _editable(get_settings()), "saved": settings.saved, "locked": locked,
            # nobody has chosen the time zone yet: the page suggests the one of the browser
            "suggest_timezone": not (locked or "TIMEZONE" in settings.saved or os.getenv("TIMEZONE", "").strip()),
            "agents": sorted(agents, key=lambda a: a["name"].lower()),
            "db_path": str(settings.db_path), "allowed_hosts": settings.allowed_hosts}


@app.put("/api/settings", dependencies=[Depends(_json_write_guard)])
def api_settings_save(body: SettingsIn):
    global settings
    changes = body.model_dump(exclude_unset=True)
    if changes.get("TIMEZONE") is not None and changes["TIMEZONE"] not in available_timezones():
        raise ApiError(422, "invalid_timezone", "The server does not know this time zone: choose another one from the list")
    given = {name: changes[name] for name in ("FRESHDESK_DOMAIN", "FRESHDESK_API_KEY") if changes.get(name)}
    if given:   # tried before saving, and before the locks: Freshdesk may take seconds to answer
        new = _with_connection(given)
        if not new.domain:
            raise ApiError(400, "domain_missing", "Enter the Freshdesk domain too: without it the API key cannot be checked")
        if new.configured and (status := check_key(new.domain, new.api_key)) != 200:
            raise _freshdesk_error(status)
    with _saving, _conn() as conn:
        conn.execute("PRAGMA synchronous=FULL")     # on the disk before secret.decrypt removes the secret of the previous key
        with db.transaction(conn):
            if changes.keys() & _locked(conn):
                raise ApiError(409, "settings_locked",
                               "Domain and time zone cannot change once tickets have been downloaded: use another database (DB_PATH in .env)")
            if changes.keys() & {"FRESHDESK_DOMAIN", "TIMEZONE"} and not db.has_tickets(conn):
                # the tickets on their way would belong to the previous account, or time zone
                if _syncing or (backfill_job.state(settings) or {}).get("running"):
                    raise ApiError(409, "sync_running", "An update or a history import is running: try again shortly")
                # start again from midnight in the new time zone: earlier days were not downloaded, so they are not verified either
                for key in ("tickets_updated_since", "complete_since", "complete_pending"):
                    db.set_state(conn, key, None)
            saved = read_saved(conn)
            for name, value in changes.items():
                if value is None:
                    saved.pop(name, None)
                elif name == "FRESHDESK_API_KEY":
                    saved[name] = secret.encrypt(settings.db_path, value)
                else:
                    saved[name] = ",".join(map(str, value)) if isinstance(value, list) else str(value)
            db.set_state(conn, "settings", json.dumps(saved))
            db.set_bots(conn, get_settings(saved).bot_agent_ids)
            if changes.keys() & {"FRESHDESK_API_KEY", "AGENT_SEARCH_TERMS"}:
                db.set_state(conn, "agents_synced_at", None)    # the list of agents is read again at the next sync
        settings = from_saved(read_saved(conn), settings.db_path)    # once it is saved, see secret.decrypt
    if changes.keys() & {"HOLIDAYS", "WORKDAYS", "WORK_HOURS"} and not limiter.refused:
        limiter.paused_until = None     # our own pause: the next cycle works it out again with the new hours
    apply_logging(settings)
    log.info("Settings changed from the page (local DB): %s", ", ".join(changes))   # names only: the key is there too
    return api_settings()


def _freshdesk_error(status: int | None) -> ApiError:
    """Why Freshdesk refused, by HTTP status; None = no answer."""
    if status == 401:
        return ApiError(400, "key_rejected", "Freshdesk rejects the API key")   # not 401: for the page it means session expired
    if status == 403:
        return ApiError(400, "key_not_allowed", "Freshdesk does not let this API key read tickets and replies: use the key of an administrator")
    if status == PARTIAL:
        return ApiError(400, "key_sees_part", "The owner of this API key cannot see all the tickets in Freshdesk, so the numbers would be too low: "
                                              "use the key of someone who can")
    if status == 404:
        return ApiError(400, "domain_not_found", "There is no Freshdesk with this domain")
    return ApiError(502, "freshdesk_unavailable", f"Freshdesk does not answer as expected ({status or 'no connection'}): try again shortly",
                    answer=status or 0)


@app.post("/api/agents/refresh", dependencies=[Depends(_json_write_guard)])
def api_agents_refresh(body: ConnectionIn):
    """Tries the key and reads the agents now, without waiting for the hourly turn of the sync. With entries not saved yet, nothing
    is written: the agents only go back to the page."""
    given = body.model_dump(exclude_none=True)
    used = _with_connection(given)
    if not used.configured:
        raise ApiError(409, "not_configured", "Freshdesk is not configured")
    if (status := check_key(used.domain, used.api_key)) != 200:
        raise _freshdesk_error(status)
    try:
        with closing(db.connect(":memory:")) if given else _conn() as conn, FreshdeskClient(used.domain, used.api_key) as freshdesk:
            sync_agents(conn, freshdesk, used, force=True)
            agents = [{"id": id, "name": name} for id, name in db.agent_names(conn).items()]
            return {"agents": agents, "error": db.get_state(conn, "agents_error")}
    except QuotaPaused:
        raise ApiError(409, "quota_paused", "Requests to Freshdesk are paused because of the API quota: try again later")
    except FreshdeskError as e:
        raise _freshdesk_error(e.status)
    except httpx.TransportError:
        raise _freshdesk_error(None)


# --- sign-in and users (only in the local DB) -------------------------------------
Name = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[^\x00-\x1f\x7f]+$")]  # it is written in the log, one line each
Password = Annotated[str, Field(max_length=auth.MAX_PASSWORD)]


Code = Annotated[str, Field(max_length=40)]  # from the app, or a recovery code


class LoginIn(BaseModel):
    name: Name
    password: Password
    code: Code | None = None


class ConfirmIn(BaseModel):
    password: Password


class CodeIn(BaseModel):
    code: Code


class DisableIn(BaseModel):
    password: Password
    code: Code


class PasswordIn(BaseModel):
    current: Password
    new: Password


class UserIn(BaseModel):
    name: Name
    admin: bool = False


class RoleIn(BaseModel):
    admin: bool


class LanguageIn(BaseModel):
    language: str = Field(pattern=r"^[a-z]{2}$")  # which languages exist is known only to the page


def _user(u: sqlite3.Row) -> dict:
    return {"id": u["id"], "name": u["name"], "admin": bool(u["admin"]), "must_change": bool(u["must_change"]),
            "totp": bool(u["totp"]), "recovery_codes": u["recovery_codes"], "language": u["language"],
            "created_at": u["created_at"], "last_login_at": u["last_login_at"]}


@app.post("/api/login", dependencies=[Depends(_json_write_guard)])
def api_login(body: LoginIn, request: Request, response: Response):
    if request.headers.get("origin", "").startswith("http://") and not auth.is_local(request):
        raise ApiError(400, "https_required", "Signing in requires HTTPS: without it, someone on the network could read the password. Open the page with https://")
    with _conn() as conn:
        user = db.find_user(conn, body.name.strip())
        who = auth.who_tries(conn, request, user)
        where = f"{who}, {request.client.host}" if request.client and who.startswith("browser") else who
        if not auth.check_password(who, body.password, user["password"] if user else None) or user is None:
            # an unknown name is not written to the log: people sometimes type the password in the wrong field
            log.warning("Sign-in refused: %s, %s", user["name"] if user else "unknown name", where)
            if db.first_admin(conn):
                raise ApiError(401, "wrong_login", "Wrong user name or password")
            raise ApiError(401, "wrong_first_login", f"Wrong user name or password. At the first sign-in the user name is {auth.FIRST_ADMIN} and the "
                           "password is in the server console, or in ADMIN_PASSWORD if it was set", name=auth.FIRST_ADMIN)
        if user["totp"]:
            if not body.code:
                log.info("Right password for %s, waiting for the 2FA code: %s", user["name"], where)
                return {"code_required": True}
            if not auth.check_code(conn, settings.db_path, who, user["id"], body.code):
                log.warning("Wrong 2FA code for %s, but with the right password: %s", user["name"], where)
                raise ApiError(401, "wrong_code", "Invalid code, or already used")
        with db.transaction(conn):
            auth.enter(conn, request, response, user["id"])
            current = db.get_user(conn, user["id"])
            # read again: if the password changed during the check, or 2FA was turned on, the session is not saved
            if current is None or (current["password"], current["totp"]) != (user["password"], user["totp"]):
                raise ApiError(401, "credentials_changed", "The password or 2FA has just changed: sign in again")
        log.info("%s signed in, from %s", user["name"], where)
        return _user(current)


@app.post("/api/logout", status_code=204, dependencies=[Depends(_json_write_guard)])
def api_logout(request: Request):
    with _conn() as conn:
        auth.leave(conn, request)
    return Response(status_code=204)


@app.get("/api/me")
def api_me(request: Request):
    return _user(request.state.user)


@app.put("/api/me/password", dependencies=[Depends(_json_write_guard)])
def api_change_password(body: PasswordIn, request: Request, response: Response):
    """Changes your own password: anyone signed in elsewhere with the old one is signed out."""
    user = request.state.user
    if body.new == body.current:
        raise ApiError(422, "same_password", "The new password is the same as the current one")
    if problem := auth.password_problem(user["name"], body.new):
        raise problem
    with _conn() as conn:
        if not auth.check_password(auth.who_tries(conn, request, user), body.current, user["password"]):
            raise ApiError(403, "wrong_current_password", "The current password is wrong")
        hashed = auth.hash_password(body.new)
        with db.transaction(conn):
            current = db.get_user(conn, user["id"])
            if not current or current["totp"] != user["totp"] or not db.set_password(conn, user["id"], hashed, must_change=False, verified=user["password"]):
                raise ApiError(409, "password_changed", "The password was changed in the meantime: sign in again")
            auth.enter(conn, request, response, user["id"])
            return _user(db.get_user(conn, user["id"]))  # pyright: ignore[reportArgumentType]: found above, in the same transaction


@app.put("/api/me/language", status_code=204, dependencies=[Depends(_json_write_guard)])
def api_language(body: LanguageIn, request: Request):
    with _conn() as conn:
        db.set_language(conn, request.state.user["id"], body.language)
    return Response(status_code=204)


def _own_password(conn, request: Request, password: str) -> str:
    """For 2FA an open session is not enough: the password is needed again. Returns who is trying."""
    who = auth.who_tries(conn, request, request.state.user)
    if not auth.check_password(who, password, request.state.user["password"]):
        raise ApiError(403, "wrong_password", "The password is wrong")
    return who


@app.post("/api/me/totp", dependencies=[Depends(_json_write_guard)])
def api_totp_start(body: ConfirmIn, request: Request):
    user = request.state.user
    if user["totp"]:
        raise ApiError(409, "totp_already_on", "2FA is already on: to change phone, turn it off first")
    with _conn() as conn:
        _own_password(conn, request, body.password)
        return auth.start_totp(conn, settings.db_path, user)


@app.put("/api/me/totp", dependencies=[Depends(_json_write_guard)])
def api_totp_confirm(body: CodeIn, request: Request, response: Response):
    user = request.state.user
    with _conn() as conn, db.transaction(conn):    # or another page could change the key after the code is checked
        current = db.get_user(conn, user["id"])
        if not current or current["password"] != user["password"]:
            raise ApiError(409, "password_changed", "The password was changed in the meantime: sign in again")
        codes = auth.confirm_totp(conn, settings.db_path, user["id"], body.code)
        if codes is None:
            raise ApiError(422, "wrong_new_code", "Invalid code: check that the time on your phone is right and type the code shown now")
        auth.enter(conn, request, response, user["id"])
    log.info("2FA turned on: %s", user["name"])
    return {"recovery_codes": codes}


@app.post("/api/me/totp/disable", status_code=204, dependencies=[Depends(_json_write_guard)])
def api_totp_disable(body: DisableIn, request: Request):
    user = request.state.user
    with _conn() as conn:
        who = _own_password(conn, request, body.password)
        if not auth.check_code(conn, settings.db_path, who, user["id"], body.code):
            raise ApiError(403, "wrong_code", "Invalid code, or already used")
        db.delete_totp(conn, user["id"])
    log.info("2FA turned off: %s", user["name"])
    return Response(status_code=204)


def _still_admin(conn, request: Request) -> None:
    """To be asked in the same transaction as the write: meanwhile another administrator may have removed this one."""
    me = auth.current_user(conn, request)
    if me is None or not me["admin"]:
        raise ApiError(403, "admin_only", "Only an administrator can do this")


def _other_user(conn, request: Request, user_id: int) -> sqlite3.Row:
    """A user other than the one asking, who is still an administrator: this way there is always one left."""
    _still_admin(conn, request)
    if user_id == request.state.user["id"]:
        raise ApiError(409, "own_user", "You cannot do this to your own user: another administrator has to")
    user = db.get_user(conn, user_id)
    if user is None:
        raise ApiError(404, "user_not_found", "User not found")
    return user


@app.get("/api/users")
def api_users():
    with _conn() as conn:
        return [_user(u) for u in db.list_users(conn)]


@app.post("/api/users", status_code=201, dependencies=[Depends(_json_write_guard)])
def api_user_create(body: UserIn, request: Request):
    name = body.name.strip()
    if not name:
        raise ApiError(422, "user_name_required", "The name is required")
    password = secrets.token_urlsafe(12)  # temporary: shown only in this response
    hashed = auth.hash_password(password)
    with _conn() as conn, db.transaction(conn):
        _still_admin(conn, request)
        try:
            user = db.create_user(conn, name, hashed, body.admin, must_change=True)
        except db.UserNameTaken:
            raise ApiError(409, "user_exists", f'There is already a user "{name}"', name=name)
    log.info("User created: %s%s", name, ", administrator" if body.admin else "")
    return {**_user(user), "password": password}


@app.put("/api/users/{user_id}", dependencies=[Depends(_json_write_guard)])
def api_user_role(user_id: Id, body: RoleIn, request: Request):
    with _conn() as conn, db.transaction(conn):
        name = _other_user(conn, request, user_id)["name"]
        db.set_admin(conn, user_id, body.admin)
        log.info("Role of %s: %s", name, "administrator" if body.admin else "read-only")
        return _user(db.get_user(conn, user_id))  # pyright: ignore[reportArgumentType]: found above, in the same transaction


@app.post("/api/users/{user_id}/password", dependencies=[Depends(_json_write_guard)])
def api_user_reset(user_id: Id, request: Request):
    password = secrets.token_urlsafe(12)
    hashed = auth.hash_password(password)
    with _conn() as conn, db.transaction(conn):
        user = _other_user(conn, request, user_id)
        db.set_password(conn, user_id, hashed, must_change=True)
        log.info("Password reset: %s", user["name"])
        return {**_user(db.get_user(conn, user_id)), "password": password}  # pyright: ignore[reportArgumentType]: found above, in the same transaction


@app.delete("/api/users/{user_id}/totp", status_code=204, dependencies=[Depends(_delete_guard)])
def api_user_totp(user_id: Id, request: Request):
    """For those who lost both phone and recovery codes."""
    with _conn() as conn, db.transaction(conn):
        user = _other_user(conn, request, user_id)
        db.delete_totp(conn, user_id)
    log.info("2FA turned off by an administrator: %s", user["name"])
    return Response(status_code=204)


@app.delete("/api/users/{user_id}", status_code=204, dependencies=[Depends(_delete_guard)])
def api_user_delete(user_id: Id, request: Request):
    with _conn() as conn, db.transaction(conn):
        user = _other_user(conn, request, user_id)
        db.delete_user(conn, user_id)
    log.info("User deleted: %s", user["name"])
    return Response(status_code=204)


METRIC_LABELS = {"taken": "first touch", "old": "follow-ups", "worked": "tickets worked", "replies": "replies sent"}


@app.get("/api/export.csv", dependencies=HEAVY)
def api_export(agents: str | None = None, from_: str | None = Query(None, alias="from"),
               to: str | None = None, granularity: str = "day", metric: str = "taken"):
    start, end = _parse_range(from_, to)
    g, m = _check_granularity(granularity), _check_metric(metric)
    only = _parse_agents(agents)
    with _conn() as conn:
        ids = only or [a["id"] for a in db.list_agents(conn)]
    h = _history(ids, start, end, g, m, only)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"metric: {METRIC_LABELS[m]}"])
    # to Excel a name starting like this is a formula: with an apostrophe in front it stays text
    names = ["'" + s["name"] if s["name"].startswith(("=", "+", "-", "@", "\t", "\r")) else s["name"] for s in h["series"]]
    w.writerow(["period"] + names + ["total", "tickets created", "created unassigned"])
    for i, p in enumerate(h["periods"]):
        w.writerow([p] + [s["values"][i] for s in h["series"]]
                   + [h["all"]["values"][i], h["created"]["values"][i], h["unassigned"]["values"][i]])
    w.writerow(["TOTAL"] + [s["total"] for s in h["series"]]
               + [h["all"]["total"], h["created"]["total"], h["unassigned"]["total"]])
    filename = f"support-tide_{m}_{g}_{start}_{end}.csv"
    return Response(
        content="﻿" + buf.getvalue(),  # BOM, so that Excel opens it correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


UI_DIR = PROJECT_DIR / "frontend" / "dist"
if UI_DIR.is_dir():
    app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
else:
    log.warning("The interface is not built (%s is missing): only the API is available", UI_DIR)
