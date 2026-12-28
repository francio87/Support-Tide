"""Aggregations: today by hour, and history by day/week/month."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Iterable, Literal

Granularity = Literal["day", "week", "month"]
UNASSIGNED = "unassigned"


# --- today, by hour --------------------------------------------------------
def hourly_series(rows: Iterable, current_hour: int) -> dict:
    """Tickets created. rows: (hour, responder_id, n). Hours from 0 to current_hour included."""
    total, unassigned = [0] * 24, [0] * 24
    for r in rows:
        total[r["hour"]] += r["n"]
        if r["responder_id"] is None:
            unassigned[r["hour"]] += r["n"]

    def pack(values: list[int]) -> dict:
        cumulative = _running(values[: current_hour + 1])
        return {"hourly": values[: current_hour + 1], "cumulative": cumulative, "total": cumulative[-1]}

    return {"unassigned": pack(unassigned), "all": pack(total)}


# --- history, by period -----------------------------------------------------
def period_key(d: date, granularity: Granularity) -> date:
    if granularity == "day":
        return d
    if granularity == "week":
        return d - timedelta(days=d.weekday())  # Monday of the ISO week
    if granularity == "month":
        return d.replace(day=1)
    raise ValueError(f"Invalid granularity: {granularity}")


def periods(start: date, end: date, granularity: Granularity) -> list[date]:
    out: list[date] = []
    p = period_key(start, granularity)
    while p <= end:
        out.append(p)
        if granularity == "day":
            p += timedelta(days=1)
        elif granularity == "week":
            p += timedelta(days=7)
        else:
            p = date(p.year + (p.month == 12), p.month % 12 + 1, 1)
    return out


def days_in_range(start: date, end: date) -> int:
    return (end - start).days + 1


def history_series(rows: Iterable, start: date, end: date, granularity: Granularity) -> dict:
    """rows: (day 'YYYY-MM-DD', responder_id, n). Returns the series by period for each
    agent present, unassigned and total; empty periods = 0."""
    plist = periods(start, end, granularity)
    index = {p: i for i, p in enumerate(plist)}
    by_agent: dict = defaultdict(lambda: [0] * len(plist))
    total = [0] * len(plist)
    for r in rows:
        d = date.fromisoformat(r["day"])
        i = index[period_key(d, granularity)]
        key = r["responder_id"] if r["responder_id"] is not None else UNASSIGNED
        by_agent[key][i] += r["n"]
        total[i] += r["n"]
    unassigned = by_agent.pop(UNASSIGNED, [0] * len(plist))
    return {
        "periods": [p.isoformat() for p in plist],
        "by_agent": dict(by_agent),
        "unassigned": unassigned,
        "total": total,
    }


# --- metrics on the agents' replies, by hour ---------------------------------
METRICS = ("taken", "old", "worked", "replies")


def metric_hourly(rows: Iterable, metric: str, agent_ids: list[int], current_hour: int) -> dict:
    """taken/replies: rows (hour, responder_id, n), can be added up.
    worked and old: rows (hour, responder_id, ticket_id); hourly = different tickets in that hour,
    cumulative = different tickets up to that hour (not the sum of the hourly values)."""
    n_hours = current_hour + 1
    hourly: dict = defaultdict(lambda: [0] * n_hours)
    cumulative: dict = {}
    if metric in ("worked", "old"):
        first_hour: dict = {}  # (agent, ticket) -> first hour of the day
        for r in rows:
            if r["hour"] >= n_hours:
                continue
            hourly[r["responder_id"]][r["hour"]] += 1
            key = (r["responder_id"], r["ticket_id"])
            first_hour[key] = min(first_hour.get(key, 99), r["hour"])
        new_per_hour: dict = defaultdict(lambda: [0] * n_hours)
        for (agent, _), h in first_hour.items():
            new_per_hour[agent][h] += 1
        for agent, vals in new_per_hour.items():
            cumulative[agent] = _running(vals)
    else:
        for r in rows:
            if r["hour"] < n_hours:
                hourly[r["responder_id"]][r["hour"]] += r["n"]
        for agent, vals in hourly.items():
            cumulative[agent] = _running(vals)

    def pack(agent) -> dict:
        h = hourly.get(agent, [0] * n_hours)
        c = cumulative.get(agent, [0] * n_hours)
        return {"hourly": list(h), "cumulative": c, "total": c[-1] if c else 0}

    everyone = [pack(a) for a in hourly]
    all_: dict = {
        "hourly": [sum(p["hourly"][i] for p in everyone) for i in range(n_hours)],
        "cumulative": [sum(p["cumulative"][i] for p in everyone) for i in range(n_hours)],
    }
    all_["total"] = all_["cumulative"][-1] if n_hours else 0
    return {
        "series": [{"agent_id": a, **pack(a)} for a in agent_ids],
        "all": all_,
    }


def _running(values: list[int]) -> list[int]:
    out, acc = [], 0
    for v in values:
        acc += v
        out.append(acc)
    return out


# --- what the work is made of: first touch (new) and follow-ups (old) -----------------------------------------
TYPICAL_DAYS, TYPICAL_MIN = 20, 5   # days used to compute the typical day; with fewer than 5 it says little
LONG_DAYS = 5                       # days of work that make a ticket long-running
COUNTS = ("new", "from_colleague", "support", "old", "reopened", "worked", "replies")


def work_tag(row) -> str | None:
    """For new tickets a colleague had already replied to: taken over, or just helped."""
    if not row["is_new"] or row["colleague_id"] is None:
        return None
    return "from_colleague" if row["responder_id"] == row["agent_id"] else "support"


def age_days(row) -> int:
    return (date.fromisoformat(row["day"]) - date.fromisoformat(row["created_local_date"])).days


def work_summary(rows: Iterable, colleagues: Iterable, start: date, end: date, granularity: Granularity) -> dict:
    """rows: db.work_by_day, colleagues: db.colleagues. Counts per agent and totals, also split by period."""
    plist = periods(start, end, granularity)
    index = {p: i for i, p in enumerate(plist)}

    def empty() -> dict:
        return {**dict.fromkeys(COUNTS, 0),
                "by_period": {k: [0] * len(plist) for k in ("new", "old", "replies")}}

    total, agents = empty(), {}
    for r in rows:
        i = index[period_key(date.fromisoformat(r["day"]), granularity)]
        for x in (agents.setdefault(r["agent_id"], {**empty(), "colleagues": {}}), total):
            for kind, n in (("new", r["new"]), ("old", r["worked"] - r["new"]), ("replies", r["replies"])):
                x[kind] += n
                x["by_period"][kind][i] += n
            x["worked"] += r["worked"]
            x["reopened"] += r["reopened"]
    for r in colleagues:
        a, support = agents[r["agent_id"]], r["n"] - r["taken"]
        a["colleagues"][r["colleague_id"]] = {"taken": r["taken"], "support": support}
        for x in (a, total):
            x["from_colleague"] += r["taken"]
            x["support"] += support
    return {"periods": [p.isoformat() for p in plist], "agents": agents, "total": total}


def total_by_agent(rows: Iterable) -> Counter:
    out = Counter()
    for r in rows:
        out[r["agent_id"]] += r["worked"]
    return out


def typical_days(rows: Iterable, full_days: set[str]) -> dict[int, float]:
    """rows: (day, responder_id, n) of tickets worked. Median per agent of the last 20 full working days
    on which they replied: holidays and absences do not lower it."""
    by_agent: dict[int, dict[str, int]] = defaultdict(dict)
    for r in rows:
        if r["day"] in full_days:
            by_agent[r["responder_id"]][r["day"]] = r["n"]
    return {a: median(days[d] for d in sorted(days)[-TYPICAL_DAYS:])
            for a, days in by_agent.items() if len(days) >= TYPICAL_MIN}
