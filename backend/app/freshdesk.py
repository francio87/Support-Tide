"""READ-ONLY client for the Freshdesk API v2.

This module only has read methods and, as a further protection, a hook blocks
any HTTP request that is not a GET: no change can be sent to Freshdesk,
not even by mistake.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Iterator

import httpx

log = logging.getLogger("freshdesk")

ALLOWED_METHODS = {"GET"}
PER_PAGE = 100
SEARCH_PER_PAGE = 30  # fixed for /search/tickets


class ReadOnlyViolation(RuntimeError):
    """Raised when a request other than GET is attempted."""


class FreshdeskError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class QuotaPaused(RuntimeError):
    """The hourly quota of the account has reached the reserve: no requests until `resume_at`."""

    def __init__(self, resume_at: datetime):
        super().__init__(f"Freshdesk API quota: requests paused until {resume_at.astimezone():%H:%M}")
        self.resume_at = resume_at


class StopRequested(RuntimeError):
    """The user asked to stop (Ctrl+C or SIGTERM): no new requests."""


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _hhmm(dt: datetime) -> str:
    return f"{dt.astimezone():%H:%M}"


class RateLimiter:
    """Spaces out the requests to Freshdesk; shared by all the clients of the process.

    - at most `per_minute` requests per minute;
    - reads the account quota from the headers (e.g. 3000/hour, shared with the other integrations)
      and always leaves at least `reserve_percent`% of the window free;
    - slows down near the reserve, spreading the remaining requests until the end of the window;
    - stops at the reserve: if `max_block` allows it, waits for the new window (backfill),
      otherwise raises QuotaPaused (server: skips sync cycles without blocking);
    - when `off_hours` says so, the reserve shrinks with the time left until the quota resets, down to
      `off_hours_percent`: credits not used by the end of the window would be lost;
    - the backfill also leaves `sync_percent`% to the server, or the updates would stop for the rest of the hour;
    - does the same with the lower limit that some requests can have, such as those on tickets (`sublimit`).
    """

    SLOW_FRACTION = 0.25        # slow down when less than 25% of the usable quota is left

    def __init__(self, per_minute: int = 120, reserve_percent: int = 40):
        self.per_minute = per_minute
        self.reserve_percent = reserve_percent
        self.off_hours_percent = 10
        self.sync_percent = 0                 # only the backfill has it
        self.max_block: float = 30.0          # longest wait before giving up (seconds)
        self.on_change: Callable[[dict], None] | None = None        # to save/show the quota: it receives snapshot()
        self.off_hours: Callable[[datetime], bool] | None = None    # None = fixed reserve
        self._lock = threading.Lock()
        self._next = 0.0
        self._last_mono = 0.0
        self.total: int | None = None
        self.remaining: int | None = None
        self.window_start: datetime | None = None
        self.window_end: datetime | None = None
        self.observed_at: datetime | None = None
        self.sublimit: tuple[int, int, datetime] | None = None     # total, remaining, end of its window
        self._clock_ahead = timedelta(0)      # of this computer, compared with Freshdesk: the windows are moved by as much
        self.paused_until: datetime | None = None
        self.refused = False                  # paused by a 429 of Freshdesk, not by the reserve
        self.slow_interval: float | None = None
        self.stop_requested = False
        self._sleeping = False
        self._warned: set[tuple[str, datetime | None]] = set()

    def configure(self, per_minute: float, reserve_percent: int | None = None, off_hours_percent: int | None = None,
                  max_block: float | None = None) -> None:
        self.per_minute = max(1, per_minute)
        before = self.reserve_percent, self.off_hours_percent
        if reserve_percent is not None:
            self.reserve_percent = reserve_percent
        if off_hours_percent is not None:
            self.off_hours_percent = off_hours_percent
        if before != (self.reserve_percent, self.off_hours_percent) and not self.refused:
            self.paused_until = None    # our own pause is worked out again: whoever lowers the reserve expects the updates to resume
        if max_block is not None:
            self.max_block = max_block

    # --- quota state ------------------------------------------------------
    def _window_valid(self, now: datetime) -> bool:
        return self.remaining is not None and (self.window_end is None or now < self.window_end)

    def _scaling(self, now: datetime) -> bool:
        return bool(self.off_hours and self.window_end and now < self.window_end and self.off_hours(now))

    def _window_seconds(self) -> float:
        start = self.window_start or self.window_end - timedelta(hours=1)
        return max(1.0, (self.window_end - start).total_seconds())

    def _stop_percent(self, now: datetime) -> float:
        """Where the updates stop, in %. Off hours the reserve gets there little by little, and until then they only slow down."""
        return self.off_hours_percent if self._scaling(now) else self.reserve_percent

    def _percent_now(self) -> float:
        """The reserve in force right now, in %."""
        now = datetime.now(timezone.utc)
        if not self._scaling(now):
            return self.reserve_percent
        left = (self.window_end - now).total_seconds() / self._window_seconds()
        return max(self.off_hours_percent, self.reserve_percent * min(1.0, left))

    def reserve(self) -> int:
        return int((self.total or 0) * self._percent_now() / 100)

    def _sync_share(self) -> float:
        """At most half of what the reserve leaves: with a very high reserve the backfill would never start."""
        return min(self.sync_percent, (100 - max(self.reserve_percent, self.off_hours_percent)) / 2)

    def _sync_part(self) -> int:
        return int((self.total or 0) * self._sync_share() / 100)

    def snapshot(self) -> dict:
        now = datetime.now(timezone.utc)
        valid = self._window_valid(now)
        return {
            "total": self.total,
            "remaining": self.remaining if valid else self.total,
            "reserve": self.reserve() if self.total else None,
            "reserve_percent": self.reserve_percent,
            "stop": int(self.total * self._stop_percent(now) / 100) if self.total else None,
            "sync_part": self._sync_part(),
            "window_end": self.window_end.isoformat() if self.window_end and valid else None,
            "window_seconds": round(self._window_seconds()) if self.window_start and self.window_end else None,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "paused_until": self.paused_until.isoformat() if self.paused_until and self.paused_until > now else None,
            "refused": bool(self.refused and self.paused_until and self.paused_until > now),
            "slow_interval": round(self.slow_interval, 1) if self.slow_interval and valid else None,
        }

    def _notify(self) -> None:
        if self.on_change:
            try:
                self.on_change(self.snapshot())
            except Exception:  # showing the quota must never stop the sync
                log.exception("Could not save the quota state")

    def _warn_once(self, kind: str, msg: str, *args) -> None:
        key = (kind, self.window_end)
        if key not in self._warned:
            self._warned.add(key)
            log.warning(msg, *args)

    def _delay(self, now_mono: float, now: datetime) -> tuple[float, datetime | None]:
        """(seconds to wait, resume time if we are at the reserve)."""
        delay = max(0.0, self._next - now_mono)
        self.slow_interval = None
        if not self._window_valid(now) or not self.total:
            return delay, None
        part = self._sync_part()
        stop = self.reserve() + part
        budget = self.remaining - stop
        resume = self.window_end or (now + timedelta(seconds=60))
        left = max(1.0, (resume - now).total_seconds())
        shrinking = self._scaling(now) and self.off_hours_percent < self.reserve_percent
        if shrinking and self.remaining > self.total * self.off_hours_percent / 100 + part:
            if budget <= 0:     # only wait until the shrinking reserve frees a credit
                self.slow_interval = self._window_seconds() * 100 / (self.total * self.reserve_percent)
                delay = max(delay, left - (self.remaining - 1 - part) * self.slow_interval)
            return delay, None
        if budget <= 0:
            return max(delay, left + 2), resume + timedelta(seconds=2)
        if budget < (self.total - stop) * self.SLOW_FRACTION:
            self.slow_interval = left / budget
            delay = max(delay, self._last_mono + self.slow_interval - now_mono)
        return delay, None

    def _sublimit_delay(self, now_mono: float, now: datetime) -> float:
        if not self.sublimit or now >= self.sublimit[2]:
            return 0.0
        total, remaining, end = self.sublimit
        usable = total * (100 - self._percent_now() - self._sync_share()) / 100
        budget = remaining - (total - usable)
        left = (end - now).total_seconds()
        if budget >= usable * self.SLOW_FRACTION:
            return 0.0
        self.slow_interval = max(self.slow_interval or 0, left / max(1, budget))
        return self._last_mono + left / budget - now_mono if budget >= 1 else left + 2

    def request_stop(self) -> None:
        """For signal handlers: stops before the next request, or at once if it is only waiting."""
        self.stop_requested = True
        if self._sleeping:
            raise StopRequested

    def sleep(self, seconds: float) -> None:
        self._sleeping = True
        try:
            while not self.stop_requested and seconds > 0:  # in slices: on shutdown the server only sets stop_requested
                time.sleep(min(seconds, 1))
                seconds -= 1
            if self.stop_requested:
                raise StopRequested
        finally:
            self._sleeping = False

    def wait(self) -> None:
        if self.stop_requested:
            raise StopRequested
        with self._lock:
            now = datetime.now(timezone.utc)
            if self.paused_until and self.paused_until > now:   # the pause also holds for the next cycles
                raise QuotaPaused(self.paused_until)
            mono = time.monotonic()
            delay, resume = self._delay(mono, now)
            delay = max(delay, self._sublimit_delay(mono, now))
            if resume is not None:
                self._warn_once("reserve",
                                "API quota at the reserve: %d credits left of %d, %d are kept free. "
                                "Resuming automatically at %s",
                                self.remaining, self.total, self.reserve() + self._sync_part(), _hhmm(resume))
                self.paused_until = resume
                self._notify()
                if delay > self.max_block:
                    raise QuotaPaused(resume)
            else:
                if self.slow_interval:
                    self._warn_once("slow",
                                    "API quota running low: %d credits left of %d (reserve %d). "
                                    "Slowing down to about one request every %.0fs until %s",
                                    self.remaining, self.total, self.reserve() + self._sync_part(), self.slow_interval,
                                    _hhmm(self.window_end) if self.window_end else "?")
                if delay > self.max_block:  # too slow for the server: skip the cycle
                    raise QuotaPaused(now + timedelta(seconds=delay))
            if delay > 0:
                self.sleep(delay)
            if resume is not None:          # new window: the next response tells the quota
                self.remaining = None
                self.paused_until = None
                self._notify()
            mono = time.monotonic()
            self._last_mono = mono
            self._next = max(mono, self._next) + 60.0 / self.per_minute

    def observe(self, headers: httpx.Headers, ok: bool = True) -> None:
        """`ok`: a good answer. The others, such as an error page, may not have the quota."""
        def num(*names: str) -> int | None:
            for n in names:
                try:
                    return int(float(headers[n]))
                except (KeyError, ValueError):
                    continue
            return None

        total = num("x-ratelimit-account-total", "x-ratelimit-total")
        remaining = num("x-ratelimit-account-remaining", "x-ratelimit-remaining")
        if total is None or remaining is None:
            if ok and self.observed_at:
                self._warn_once("headers", "Freshdesk no longer says how much API quota is left: only MAX_REQUESTS_PER_MINUTE applies")
            return
        sub_total, sub_remaining = num("x-ratelimit-sublimit-total"), num("x-ratelimit-sublimit-remaining")
        with self._lock:
            first = self.total is None
            self.total, self.remaining = total, remaining
            self.observed_at = datetime.now(timezone.utc)
            try:
                ahead = self.observed_at - parsedate_to_datetime(headers["date"])
            except (KeyError, ValueError, TypeError):
                ahead = self._clock_ahead
            if abs(ahead - self._clock_ahead) > timedelta(seconds=3):   # less is the time of the answer: the windows would move every time
                self._clock_ahead = ahead

            def moment(name: str) -> datetime | None:
                at = _parse_dt(headers.get(name))
                return at and at + self._clock_ahead

            self.window_start = moment("x-ratelimit-account-window-start-at")
            self.window_end = moment("x-ratelimit-account-window-end-at")
            if sub_total and sub_remaining is not None:     # the answers of the other requests do not have it
                end = moment("x-ratelimit-sublimit-window-end-at") or self.observed_at + timedelta(minutes=1)
                self.sublimit = sub_total, sub_remaining, end
            self.paused_until, self.refused = None, False
        if first:
            log.info("API quota: %d credits left of %d%s, current reserve %d (%d%%)", remaining, total,
                     f" until {_hhmm(self.window_end)}" if self.window_end else "",
                     self.reserve(), round(self._percent_now()))
        self._notify()

    def wait_retry_after(self, seconds: int) -> None:
        """429 response: waits as long as Freshdesk asks, or gives up if that is over `max_block`."""
        resume = datetime.now(timezone.utc) + timedelta(seconds=seconds)
        log.warning("Freshdesk rate limit reached (429): waiting %ss, until %s", seconds, _hhmm(resume))
        self.paused_until, self.refused = resume, True
        self._notify()      # the page must say it, even if it is short
        if seconds > self.max_block:
            raise QuotaPaused(resume)
        self.sleep(seconds)
        self.paused_until, self.refused = None, False


limiter = RateLimiter()


def _enforce_read_only(request: httpx.Request) -> None:
    if request.method.upper() not in ALLOWED_METHODS:
        raise ReadOnlyViolation(
            f"Blocked {request.method} request to {request.url}: the Freshdesk client is read-only"
        )


def make_http_client(domain: str, api_key: str, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://{domain}.freshdesk.com/api/v2",
        auth=(api_key, "X"),
        headers={"Accept": "application/json", "User-Agent": "support-tide/1.0 (read-only)"},
        timeout=httpx.Timeout(30.0),
        event_hooks={"request": [_enforce_read_only]},
        transport=transport,
    )


PARTIAL = 206    # from check_key: the key works, but does not see every ticket


def sees_every_ticket(me: dict) -> bool:
    """`me`: the owner of the key. 1 = Global Access, 2 = Group Access, 3 = Restricted Access. Missing, it says nothing."""
    return me.get("ticket_scope") in (None, 1)


def check_key(domain: str, api_key: str) -> int | None:
    """Tries what every update needs: the list of tickets, the replies and the search, on every ticket and not only on some.
    Not the list of agents, which has a fallback.
    HTTP status of the first one refused: 200 = all accepted, None = no answer. It does not go through `limiter`, which may be
    paused because of the previous key, nor does it try again: someone is waiting."""
    with make_http_client(domain, api_key) as http:
        try:
            resp = http.get("/tickets", params={"per_page": 1})
            if resp.status_code != 200:
                return resp.status_code
            for ticket in resp.json():      # none in a new account: there are no replies to try
                resp = http.get(f"/tickets/{int(ticket['id'])}/conversations", params={"per_page": 1})
                if resp.status_code != 200:
                    return resp.status_code
            resp = http.get("/search/tickets", params={"query": '"status:2"'})
            if resp.status_code != 200:
                return resp.status_code
            resp = http.get("/agents/me")
            return PARTIAL if resp.status_code == 200 and not sees_every_ticket(resp.json()) else 200
        except httpx.TransportError:
            return None
        except (ValueError, TypeError, KeyError, AttributeError):   # not a list of tickets, e.g. a maintenance page
            return 502


def _next_link(resp: httpx.Response) -> bool:
    link = resp.headers.get("link", "")
    return bool(re.search(r'rel="?next"?', link))


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FreshdeskClient:
    def __init__(self, domain: str, api_key: str, transport: httpx.BaseTransport | None = None):
        self._http = make_http_client(domain, api_key, transport)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "FreshdeskClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- the only HTTP access point: GET only -----------------------------
    def _get(self, path: str, params: dict, kind: type = list) -> httpx.Response:
        for attempt in range(6):
            limiter.wait()
            try:
                resp = self._http.get(path, params=params)
            except httpx.TransportError as e:
                if attempt == 5:
                    raise
                log.warning("Network unavailable on %s (%s), retrying in %ss", path, type(e).__name__, 2 ** attempt)
                limiter.sleep(2 ** attempt)
                continue
            limiter.observe(resp.headers, resp.is_success)
            if resp.status_code == 429:
                try:
                    wait = int(float(resp.headers.get("retry-after", "60")))
                except (ValueError, OverflowError):
                    wait = 60
                limiter.wait_retry_after(min(max(1, wait), 3600))  # no limit is longer than an hour: more would be a mistake
                continue
            if resp.status_code >= 500 and attempt < 5:
                log.warning("Freshdesk %s on %s, retrying in %ss", resp.status_code, path, 2 ** attempt)
                limiter.sleep(2 ** attempt)
                continue
            if resp.status_code >= 400:
                raise FreshdeskError(f"Freshdesk {resp.status_code} on {path}: {resp.text[:300]}", resp.status_code)
            try:
                valid = isinstance(resp.json(), kind)
            except ValueError:  # e.g. a maintenance page
                valid = False
            if not valid:
                raise FreshdeskError(f"Unexpected answer ({resp.status_code}) on {path}: {resp.text[:300]}", 502)
            return resp
        raise FreshdeskError(f"Too many failed attempts on {path}")

    # --- read methods -----------------------------------------------------
    def list_agents(self) -> list[dict]:
        agents: list[dict] = []
        page = 1
        while True:
            resp = self._get("/agents", {"per_page": PER_PAGE, "page": page})
            agents.extend(resp.json())
            if not _next_link(resp):
                return agents
            page += 1

    def get_me(self) -> dict:
        """The agent who owns the API key (allowed for every role)."""
        return self._get("/agents/me", {}, dict).json()

    def search_agents(self, term: str) -> list[dict]:
        """Searches agents by name/email (also allowed for roles other than administrator).
        Returns [{id, name, email, ...}]; needs at least 2 characters."""
        return self._get("/agents/autocomplete", {"term": term}).json()

    def get_ticket(self, ticket_id: int) -> dict:
        """One ticket with its dates (`stats`)."""
        return self._get(f"/tickets/{int(ticket_id)}", {"include": "stats"}, dict).json()

    def list_conversations(self, ticket_id: int) -> list[dict]:
        """The messages of a ticket (replies, notes, customer messages)."""
        out: list[dict] = []
        page = 1
        while True:
            resp = self._get(f"/tickets/{int(ticket_id)}/conversations", {"per_page": PER_PAGE, "page": page})
            out.extend(resp.json())
            if not _next_link(resp):
                return out
            page += 1

    def search_tickets(self, query: str) -> tuple[list[dict], int]:
        """Searches tickets (GET /search/tickets). Freshdesk gives at most
        10 pages of 30 results; returns (results, declared total).

        If a ticket leaves the list between two pages, the others shift and the first of the next page would be lost:
        the search starts again, twice at most."""
        results: list[dict] = []
        total, page, restarts = 0, 1, 0
        while page <= 10:
            data = self._get("/search/tickets", {"query": f'"{query}"', "page": page}, dict).json()
            before, total = total, data.get("total", 0)
            if total < before and restarts < 2:
                results, total, page, restarts = [], 0, 1, restarts + 1
                continue
            results.extend(data.get("results", []))
            # rely on the declared total: it includes tickets we cannot see, which can make pages shorter
            if page * SEARCH_PER_PAGE >= total or not data.get("results"):
                break
            page += 1
        return results, total

    def list_tickets_updated_since(self, since: datetime, stats: bool = False) -> Iterator[dict]:
        """All the tickets updated since `since`, in ascending order of updated_at.

        With `stats` each page costs 2 credits instead of 1 and the tickets also carry the last
        reply of an agent (`stats.agent_responded_at`).
        Each request starts again from the last updated_at seen, not from "page 2, 3...": if a ticket already seen is
        updated during the listing it moves to the end, the others shift and the first of the next page would be lost.
        So a ticket updated in the meantime can arrive twice. This also avoids the 300-page limit.
        """
        cursor, page = since, 1
        seen: set[tuple[int, str]] = set()
        while True:
            resp = self._get("/tickets", {
                "updated_since": iso_utc(cursor), "order_by": "updated_at", "order_type": "asc",
                "per_page": PER_PAGE, "page": page, **({"include": "stats"} if stats else {})})
            batch = resp.json()
            for t in batch:
                if (t["id"], t["updated_at"]) not in seen:
                    seen.add((t["id"], t["updated_at"]))
                    yield t
            if not _next_link(resp) or not batch:
                return
            last = datetime.fromisoformat(batch[-1]["updated_at"].replace("Z", "+00:00"))
            # the next page is needed only if the whole page has the same date
            cursor, page = (last, 1) if last > cursor else (cursor, page + 1)
