"""Working days: Monday to Friday, without the public holidays chosen in Settings,
with the exceptions of the Calendar (saved only in the local DB)."""
from __future__ import annotations

import sqlite3
from calendar import isleap
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import Mapping
from zoneinfo import ZoneInfo

from . import db

WORK, HALF, CLOSED = "work", "half", "closed"
WEIGHTS = {WORK: 1.0, HALF: 0.5, CLOSED: 0.0}
KINDS = tuple(WEIGHTS)

_FIXED = [
    (1, 1, "new_year"),
    (1, 6, "epiphany"),
    (4, 25, "liberation_day"),
    (5, 1, "labour_day"),
    (6, 2, "republic_day"),
    (8, 15, "assumption"),
    (11, 1, "all_saints"),
    (12, 8, "immaculate_conception"),
    (12, 25, "christmas"),
    (12, 26, "st_stephen"),
]


def easter(year: int) -> date:
    """Easter Sunday (Gregorian calendar, anonymous algorithm published by Meeus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


@lru_cache(maxsize=64)
def italian_holidays(year: int) -> dict[date, str]:
    out = {date(year, mo, d): name for mo, d, name in _FIXED}
    out[easter(year) + timedelta(days=1)] = "easter_monday"
    if year >= 2026:  # Saint Francis, a public holiday again from 2026
        out[date(year, 10, 4)] = "st_francis"
    return dict(sorted(out.items()))


def parse_holidays(text: str) -> tuple[str, ...]:
    """HOLIDAYS as in the .env: `italy` and days of every year (MM-DD), separated by commas; `none` = no public holidays."""
    found = (h.strip().lower() for h in text.split(","))
    # 2024: a leap year, 02-29 is a good day
    return tuple(dict.fromkeys(h if h == "italy" else datetime.strptime(f"2024-{h}", "%Y-%m-%d").strftime("%m-%d")
                               for h in found if h not in ("", "none")))


@lru_cache(maxsize=64)
def holidays(year: int, chosen: tuple[str, ...]) -> dict[date, str]:
    """Day -> code the page translates."""
    days = {date(year, *map(int, h.split("-"))): "custom_holiday" for h in chosen if h != "italy" and (h != "02-29" or isleap(year))}
    return days | (italian_holidays(year) if "italy" in chosen else {})


def day_kinds(conn: sqlite3.Connection, start: date, end: date, chosen: tuple[str, ...]) -> dict[date, str]:
    """What the functions below need to know about these days: public holidays closed, and on top the exceptions of the Calendar."""
    closed = {d: CLOSED for year in range(start.year, end.year + 1) for d in holidays(year, chosen)}
    return closed | {d: o["kind"] for d, o in db.list_overrides(conn, start, end).items()}


def default_reason(d: date, chosen: tuple[str, ...]) -> str | None:
    """Why the day is not a working day by default, as a code the page translates (None = working day)."""
    holiday = holidays(d.year, chosen).get(d)
    if holiday:
        return holiday
    if d.weekday() == 5:
        return "saturday"
    if d.weekday() == 6:
        return "sunday"
    return None


def weight(d: date, kinds: Mapping[date, str]) -> float:
    """How much the day counts in the averages: 1 working day, 0.5 half day, 0 not a working day. `kinds`: see day_kinds."""
    return WEIGHTS[kinds.get(d) or (WORK if d.weekday() < 5 else CLOSED)]


def is_workday(d: date, kinds: Mapping[date, str]) -> bool:
    return weight(d, kinds) > 0


def workdays_in_range(start: date, end: date, kinds: Mapping[date, str]) -> float:
    return sum(weight(start + timedelta(days=i), kinds) for i in range((end - start).days + 1))


def elapsed_workdays(start: datetime, end: datetime, tz: ZoneInfo, kinds: Mapping[date, str]) -> float:
    """Working days elapsed between two instants: 24 hours of a working day = 1, closed days do not count."""
    first, last = start.astimezone(tz).date(), end.astimezone(tz).date()
    total, d = 0.0, first
    while d <= last:
        if first < d < last:
            total += weight(d, kinds)
            d += timedelta(days=1)
            continue
        # as timestamps: when the clocks change the day lasts 23 or 25 hours
        day0 = datetime.combine(d, time.min, tz).timestamp()
        day1 = datetime.combine(d + timedelta(days=1), time.min, tz).timestamp()
        overlap = min(day1, end.timestamp()) - max(day0, start.timestamp())
        total += weight(d, kinds) * max(0.0, overlap) / (day1 - day0)
        d += timedelta(days=1)
    return total
