from datetime import date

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


def test_default_reason_and_exceptions():
    sat, xmas, mon = date(2026, 12, 19), date(2026, 12, 25), date(2026, 12, 21)
    assert [w.default_reason(d, ("italy",)) for d in (mon, sat, xmas)] == [None, "saturday", "christmas"]
    assert not w.is_workday(sat, {}) and w.is_workday(mon, {})
    conn = db.connect(":memory:")
    db.set_override(conn, xmas, w.WORK, None)
    db.set_override(conn, mon, w.CLOSED, None)
    kinds = w.day_kinds(conn, date(2025, 12, 1), date(2026, 12, 31), ("italy",))       # also across two years
    assert w.is_workday(xmas, kinds) and not w.is_workday(mon, kinds)
    assert not w.is_workday(date(2025, 12, 25), kinds) and not w.is_workday(date(2026, 1, 6), kinds)


@pytest.mark.parametrize("text, chosen", [
    ("italy", ("italy",)), ("none", ()), (" Italy, 6-29,06-29 ", ("italy", "06-29")), ("07-04,12-25", ("07-04", "12-25"))])
def test_holidays_can_be_chosen(text, chosen):
    assert w.parse_holidays(text) == chosen
    days = w.holidays(2026, chosen)
    assert (date(2026, 1, 6) in days) == ("italy" in chosen)
    assert days.get(date(2026, 6, 29)) == ("custom_holiday" if "06-29" in chosen else None)
    assert days.get(date(2026, 12, 25)) == ("christmas" if "italy" in chosen else "custom_holiday" if chosen else None)


def test_a_holiday_on_29_february_exists_only_in_leap_years():
    chosen = w.parse_holidays("02-29")
    assert list(w.holidays(2028, chosen)) == [date(2028, 2, 29)] and not w.holidays(2026, chosen)
