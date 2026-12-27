"""Working days: the days of the week chosen in Settings, without the public holidays chosen there,
with the exceptions of the Calendar (saved only in the local DB)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from typing import TYPE_CHECKING, Mapping
from zoneinfo import ZoneInfo

from . import db

if TYPE_CHECKING:
    from .config import Settings

WORK, HALF, CLOSED = "work", "half", "closed"
WEIGHTS = {WORK: 1.0, HALF: 0.5, CLOSED: 0.0}
KINDS = tuple(WEIGHTS)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MONDAY, THURSDAY = 0, 3

_ITALY = [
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


def italian_holidays(year: int) -> dict[date, str]:
    out = {date(year, mo, d): name for mo, d, name in _ITALY}
    out[easter(year) + timedelta(days=1)] = "easter_monday"
    if year >= 2026:  # Saint Francis, a public holiday again from 2026
        out[date(year, 10, 4)] = "st_francis"
    return out


def _from_day(year: int, month: int, day: int, weekday: int) -> date:
    """The first such weekday from that day on: from the 15th = the third of the month."""
    d = date(year, month, day)
    return d + timedelta(days=(weekday - d.weekday()) % 7)


def us_holidays(year: int) -> dict[date, str]:
    """The federal ones (5 U.S.C. 6103). On a Saturday they are observed on the Friday before, on a Sunday on the Monday after."""
    fixed = {date(year, 1, 1): "new_year", date(year, 7, 4): "independence_day", date(year, 11, 11): "veterans_day", date(year, 12, 25): "christmas"}
    if year >= 2021:
        fixed[date(year, 6, 19)] = "juneteenth"
    observed = [d + timedelta(days={5: -1, 6: 1}[d.weekday()]) for d in (*fixed, date(year + 1, 1, 1)) if d.weekday() > 4]
    return fixed | {d: "moved_holiday" for d in observed if d.year == year} | {     # 1 January can be observed on 31 December
        _from_day(year, 1, 15, MONDAY): "martin_luther_king", _from_day(year, 2, 15, MONDAY): "washington_birthday",
        _from_day(year, 5, 25, MONDAY): "memorial_day", _from_day(year, 9, 1, MONDAY): "labor_day",
        _from_day(year, 10, 8, MONDAY): "columbus_day", _from_day(year, 11, 22, THURSDAY): "thanksgiving"}


def english_holidays(year: int) -> dict[date, str]:
    """The bank holidays of England and Wales. On a weekend they move to the next working day that is still free.
    Those proclaimed for one year only, such as a coronation, are not here."""
    fixed = {date(year, 1, 1): "new_year", date(year, 12, 25): "christmas", date(year, 12, 26): "boxing_day"}
    out = fixed | {easter(year) - timedelta(days=2): "good_friday", easter(year) + timedelta(days=1): "easter_monday",
                   _from_day(year, 5, 1, MONDAY): "early_may", _from_day(year, 5, 25, MONDAY): "spring_bank_holiday",
                   _from_day(year, 8, 25, MONDAY): "summer_bank_holiday"}
    for d in fixed:
        if d.weekday() > 4:
            while d.weekday() > 4 or d in out:
                d += timedelta(days=1)
            out[d] = "moved_holiday"
    return out


# HOLIDAYS -> its public holidays. `custom` and `none` have none: with `custom` the page asks the administrator to mark them in the Calendar.
HOLIDAYS = {"italy": italian_holidays, "us": us_holidays, "england": english_holidays, "custom": lambda year: {}, "none": lambda year: {}}


@lru_cache(maxsize=64)
def holidays(year: int, chosen: str) -> dict[date, str]:
    """Day -> code the page translates."""
    return HOLIDAYS[chosen](year)


def parse_holidays(text: str) -> str:
    chosen = text.strip().lower()
    if chosen not in HOLIDAYS:
        raise ValueError(f"HOLIDAYS must be one of {', '.join(HOLIDAYS)}")
    return chosen


def parse_workdays(text: str) -> tuple[str, ...]:
    """WORKDAYS as in the .env: `mon,tue`, in any order. With no day at all the waits would never grow."""
    found = {d.strip().lower() for d in text.split(",")} - {""}
    if not found or not found <= set(WEEKDAYS):
        raise ValueError(f"WORKDAYS must be one or more of {','.join(WEEKDAYS)}")
    return tuple(d for d in WEEKDAYS if d in found)


def parse_hours(text: str) -> tuple[int, int]:
    """WORK_HOURS as in the .env: `7-20`, `0-24` = always open, `22-6` = until the next morning."""
    start, _, end = text.partition("-")
    hours = int(start), int(end)
    if not (0 <= hours[0] <= 23 and 1 <= hours[1] <= 24 and hours[0] != hours[1]):
        raise ValueError("WORK_HOURS must be two different hours, such as 7-20: from 0 to 23 the first, from 1 to 24 the second")
    return hours


def day_kinds(conn: sqlite3.Connection, start: date, end: date, settings: Settings) -> dict[date, str]:
    """What the functions below need to know about these days, and only these: the closed ones, and on top the exceptions of the Calendar."""
    days = (start + timedelta(days=i) for i in range((end - start).days + 1))
    return {d: CLOSED for d in days if default_reason(d, settings)} | {d: o["kind"] for d, o in db.list_overrides(conn, start, end).items()}


def default_reason(d: date, settings: Settings) -> str | None:
    """Why the day is not a working day by default, as a code the page translates (None = working day)."""
    return holidays(d.year, settings.holidays).get(d) or (None if WEEKDAYS[d.weekday()] in settings.workdays else "rest_day")


def weight(d: date, kinds: Mapping[date, str]) -> float:
    """How much the day counts in the averages: 1 working day, 0.5 half day, 0 not a working day. `kinds`: see day_kinds."""
    return WEIGHTS[kinds.get(d, WORK)]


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
