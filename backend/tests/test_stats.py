from datetime import date

from app import stats


def row(**kw):
    return kw


def test_hourly_series_cumulative_and_unassigned():
    rows = [row(hour=8, responder_id=1, n=2), row(hour=9, responder_id=1, n=1),
            row(hour=9, responder_id=2, n=3), row(hour=9, responder_id=None, n=4),
            row(hour=11, responder_id=1, n=5)]  # later than current_hour=10
    s = stats.hourly_series(rows, current_hour=10)
    assert s["all"]["hourly"] == [0] * 8 + [2, 8, 0] and s["all"]["cumulative"][8:] == [2, 10, 10]
    assert s["unassigned"]["total"] == 4 and s["all"]["total"] == 10


def test_periods_week_and_month():
    weeks = stats.periods(date(2026, 12, 2), date(2026, 12, 16), "week")
    assert weeks == [date(2026, 11, 30), date(2026, 12, 7), date(2026, 12, 14)]
    months = stats.periods(date(2026, 11, 15), date(2027, 1, 3), "month")
    assert months == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]


def test_history_fills_gaps_and_groups_by_month():
    rows = [row(day="2026-12-14", responder_id=1, n=2), row(day="2026-12-16", responder_id=1, n=1),
            row(day="2026-12-16", responder_id=None, n=5)]
    h = stats.history_series(rows, date(2026, 12, 14), date(2026, 12, 16), "day")
    assert h["periods"] == ["2026-12-14", "2026-12-15", "2026-12-16"]
    assert h["by_agent"][1] == [2, 0, 1]
    assert h["unassigned"] == [0, 0, 5]
    assert h["total"] == [2, 0, 6]
    rows = [row(day="2026-11-30", responder_id=1, n=1), row(day="2026-12-01", responder_id=1, n=2)]
    h = stats.history_series(rows, date(2026, 11, 1), date(2026, 12, 31), "month")
    assert h["by_agent"][1] == [1, 2]
