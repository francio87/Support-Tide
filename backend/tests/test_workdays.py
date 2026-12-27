from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from app import db, workdays as w


def test_easter():
    assert w.easter(2024) == date(2024, 3, 31)
    assert w.easter(2026) == date(2026, 4, 5)
    assert w.easter(2027) == date(2027, 3, 28)


def test_italian_holidays():
    h = w.italian_holidays(2026)
    assert date(2026, 4, 6) in h  # Easter Monday
    for m, d in [(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26), (10, 4)]:
        assert date(2026, m, d) in h
    assert len(h) == 12
    assert date(2025, 10, 4) not in w.italian_holidays(2025)  # Saint Francis only from 2026


def test_us_holidays():
    """5 U.S.C. 6103: Independence Day 2027 is on a Sunday, Christmas 2027 and New Year's Day 2028 on a Saturday."""
    weekdays = lambda year: [f"{d:%m-%d}" for d in sorted(w.us_holidays(year)) if d.weekday() < 5]
    assert weekdays(2026) == ["01-01", "01-19", "02-16", "05-25", "06-19", "07-03", "09-07", "10-12", "11-11", "11-26", "12-25"]
    assert weekdays(2027) == ["01-01", "01-18", "02-15", "05-31", "06-18", "07-05", "09-06", "10-11", "11-11", "11-25", "12-24", "12-31"]
    assert weekdays(2028)[0] == "01-17" and w.us_holidays(2027)[date(2027, 12, 31)] == "moved_holiday"


def test_english_holidays():
    """The list published on https://www.gov.uk/bank-holidays.json, read on 27/12/2026."""
    official = {2026: "01-01 04-03 04-06 05-04 05-25 08-31 12-25 12-28", 2027: "01-01 03-26 03-29 05-03 05-31 08-30 12-27 12-28",
                2028: "01-03 04-14 04-17 05-01 05-29 08-28 12-25 12-26", 2029: "01-01 03-30 04-02 05-07 05-28 08-27 12-25 12-26"}
    for year, days in official.items():
        assert " ".join(f"{d:%m-%d}" for d in sorted(w.english_holidays(year)) if d.weekday() < 5) == days
    assert w.english_holidays(2033)[date(2033, 12, 27)] == "moved_holiday"      # Christmas on a Sunday: Monday is Boxing Day


def test_every_holiday_has_a_name():
    texts = (Path(__file__).parents[2] / "frontend/src/i18n/en.ts").read_text()     # the build checks the other languages against it
    codes = {code for chosen in w.HOLIDAYS for year in (2026, 2027) for code in w.holidays(year, chosen).values()} | {"rest_day"}
    assert len(codes) > 25 and [c for c in codes if f" {c}: " not in texts] == []


def test_default_reason_and_exceptions(settings):
    mon, sat, sun, xmas = date(2026, 12, 14), date(2026, 12, 19), date(2026, 12, 20), date(2026, 12, 25)
    reasons = lambda **changes: [w.default_reason(d, replace(settings, **changes)) for d in (mon, sat, sun, xmas)]
    assert reasons() == [None, "rest_day", "rest_day", "christmas"]
    assert reasons(holidays="custom", workdays=("mon", "tue", "wed", "thu", "sun")) == [None, "rest_day", None, "rest_day"]
    assert reasons(workdays=w.WEEKDAYS) == [None, None, None, "christmas"]
    conn = db.connect(settings.db_path)
    db.set_override(conn, xmas, "work", None)
    db.set_override(conn, mon, "closed", None)
    kinds = w.day_kinds(conn, date(2025, 12, 1), date(2026, 12, 31), settings)       # also across two years
    assert w.is_workday(xmas, kinds) and not w.is_workday(mon, kinds) and not w.is_workday(sat, kinds)
    assert not w.is_workday(date(2025, 12, 25), kinds) and not w.is_workday(date(2026, 1, 6), kinds)


def test_settings_of_the_env():
    assert w.parse_holidays(" US ") == "us"
    assert w.parse_workdays("sun, Mon,mon") == ("mon", "sun")
    assert [w.parse_hours(h) for h in ("7-20", "0-24", " 22 - 6 ")] == [(7, 20), (0, 24), (22, 6)]
    for parse, wrong in ((w.parse_holidays, ("france", "none", "italy,06-29")), (w.parse_workdays, (",", "mon,xyz", "mon-fri")),
                         (w.parse_hours, ("7", "7-7", "24-6", "7-25", "7-0", "-1-5", "7:30-20"))):
        for text in wrong:
            with pytest.raises(ValueError):
                parse(text)
