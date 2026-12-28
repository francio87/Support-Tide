"""Compares the speed of two versions of the app, with the same data and the same requests. It is not one of the tests: it takes minutes.

  bench.py data ROOT DB [--scale 10]     made-up tickets, always the same, saved with the code of that version
  bench.py answers ROOT DB FILE [PORT]   the answers of the API to many requests: with two versions the files must be identical
  bench.py compare A DB_A B DB_B --part P    speed of the two versions, taking turns (A with itself = the error of the measure).
                                         Parts, never two at the same time: single, together, normal, writes

ROOT, A and B are folders with a version of the project, run with its own code. The databases are copied before use.
Freshdesk is simulated in memory: nothing leaves the computer."""
from __future__ import annotations

import argparse
import gzip
import http.client
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median, quantiles
from urllib.parse import urlencode

USERS, BOT, FIRST = 20, 9000, 100_000
PATIENCE = 60  # seconds: after that nginx gives up too
AGENTS = [9001 + i for i in range(16)]
WEIGHTS = [100, 90, 80, 70, 60, 55, 50, 40, 35, 30, 20, 10, 8, 6, 4, 2]  # made up: some agents do much more than others
END = datetime(2026, 12, 24, 17, tzinfo=timezone.utc)  # fixed: the same requests on any day
DAYS = [d for d in (END - timedelta(days=n) for n in range(207)) if d.weekday() < 5]


# --- made-up data -------------------------------------------------------------------
def iso(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def made_up(id: int) -> tuple[dict, list[dict]]:
    """Ticket and messages as Freshdesk sends them. They depend only on the number."""
    r = random.Random(id)
    at = r.choice(DAYS).replace(hour=r.choice((7, 8, 8, 9, 9, 10, 10, 11, 13, 14, 14, 15, 15, 16)), minute=r.randrange(60), second=r.randrange(60))
    agent, helper = r.choices(AGENTS, WEIGHTS, k=2)
    messages, created, last = [], at, None
    for n in range(min(30, int(r.expovariate(1 / 6)))):
        at += timedelta(minutes=r.randrange(5, 90)) if r.random() < .55 else timedelta(days=r.randrange(1, 9), minutes=r.randrange(400))
        if at > END:
            break
        kind = r.random()
        incoming, private = kind < .18, .18 <= kind < .39
        user = 5_000_000 + id if incoming else BOT if n == 0 and r.random() < .7 else helper if r.random() < .2 else agent
        messages.append({"id": id * 100 + n, "user_id": user, "created_at": iso(at), "incoming": incoming, "private": private,
                         "source": 2 if private else 0, "to_emails": [], "from_email": None})
        if not incoming and not private and user != BOT:
            last = iso(at)
    status = r.choices((5, 3, 8, 2), (75, 20, 3, 2))[0]
    return {"id": id, "created_at": iso(created), "updated_at": iso(max(created, min(at, END))), "status": status, "priority": r.randrange(1, 5),
            "source": r.choices((2, 1, 3, 10), (90, 5, 3, 2))[0], "responder_id": None if r.random() < .03 else agent,
            "subject": f"Request {id} " + "x" * r.randrange(50), "due_by": iso(created + timedelta(days=5)), "fr_due_by": iso(created + timedelta(days=1)),
            "stats": {"agent_responded_at": last, "status_updated_at": iso(min(at, END)), "pending_since": iso(min(at, END)) if status == 3 else None}}, messages


def make_data(root: str, path: str, scale: float) -> None:
    db = load(root, path).db
    from zoneinfo import ZoneInfo
    tz, start = ZoneInfo("Europe/Rome"), time.monotonic()
    conn = db.connect(path)
    db.set_bots(conn, [BOT])
    db.upsert_agents(conn, [{"id": a, "name": f"Agent Name {a}", "email": f"a{a}@example.com"} for a in (BOT, *AGENTS)])
    ids = range(FIRST, FIRST + int(6000 * scale))
    for i in range(0, len(ids), 100):
        batch = [made_up(id) for id in ids[i:i + 100]]
        db.upsert_tickets(conn, [t for t, _ in batch], tz)
        for t, messages in batch:
            db.replace_conversations(conn, t["id"], messages, tz, t["updated_at"])
    for key, value in {"complete_since": iso(DAYS[-1])[:10], "tickets_updated_since": iso(END), "last_sync_at": iso(END), "last_sync_ok": "1",
                       "replies_since": iso(DAYS[-1]), "customer_messages_since": iso(DAYS[-1]), "assignments_since": iso(END - timedelta(days=60))}.items():
        db.set_state(conn, key, value)
    conn.close()
    print(f"{len(ids)} tickets saved in {time.monotonic() - start:.1f} s, {Path(path).stat().st_size / 2**20:.1f} MB")


# --- the app, with a simulated Freshdesk ----------------------------------------------
def load(root: str, path: str, sync: bool = False):
    sys.path.insert(0, str(Path(root, "backend").resolve()))
    os.environ.update(DB_PATH=str(Path(path).resolve()), FRESHDESK_DOMAIN="bench", FRESHDESK_API_KEY="bench" if sync else "", TIMEZONE="Europe/Rome",
                      BOT_AGENT_IDS=bots(path), SYNC_SECONDS="30", MAX_REQUESTS_PER_MINUTE="1000", AGENT_SEARCH_TERMS="", ALLOWED_HOSTS="",
                      ADMIN_PASSWORD="bench-" + "0123456789" * 2, TICKET_BASE_URL="", LOG_LEVEL="WARNING")
    import app.db
    return app


def bots(path: str) -> str:
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as c:
            return ",".join(map(str, json.loads(c.execute("SELECT value FROM sync_state WHERE key = 'bot_agent_ids'").fetchone()[0])))
    except (sqlite3.Error, TypeError):
        return str(BOT)


def freshdesk(request):
    """At every sync 60 tickets were updated, each with one more reply."""
    import httpx
    path, now = request.url.path.removeprefix("/api/v2"), datetime.now(timezone.utc)
    if path == "/tickets":
        since = datetime.fromisoformat(request.url.params["updated_since"])
        ids = random.sample(range(FIRST, FIRST + 6000), 60) if now - since > timedelta(seconds=20) else []
        return httpx.Response(200, json=[{**made_up(id)[0], "updated_at": iso(now), "stats": {**made_up(id)[0]["stats"], "agent_responded_at": iso(now)}} for id in ids])
    if path.endswith("/conversations"):
        id = int(path.split("/")[2])
        new = {"id": id * 100 + 50, "user_id": AGENTS[id % 16], "created_at": iso(now), "incoming": False, "private": False, "source": 0, "to_emails": []}
        return httpx.Response(200, json=[*made_up(id)[1], new])
    if path == "/search/tickets":
        return httpx.Response(200, json={"total": 301, "results": []})
    if path.startswith("/tickets/"):
        return httpx.Response(200, json=made_up(int(path.split("/")[2]))[0])
    return httpx.Response(200, json=[{"id": a, "contact": {"name": f"Agent Name {a}", "email": f"a{a}@example.com"}} for a in (BOT, *AGENTS)] if path == "/agents" else [])


def serve(root: str, path: str, port: int, sync: bool) -> None:
    load(root, path, sync)
    import httpx
    import uvicorn
    from app import auth, db, freshdesk as client, main
    real = client.make_http_client
    client.make_http_client = lambda domain, key, transport=None: real(domain, key, httpx.MockTransport(freshdesk))
    with main._conn() as conn:
        users = [db.find_user(conn, f"bench{i}") or db.create_user(conn, f"bench{i}", "-", False, False) for i in range(USERS)]
        print(json.dumps([auth.new_session(conn, u["id"]) for u in users]), flush=True)
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning", http="app.connections:Protocol", ws="none")  # as run.sh does


class Server:
    def __init__(self, root: str, path: str, port: int, sync: bool = True):
        self.folder = tempfile.mkdtemp(prefix="bench-")  # a copy of the database: every round starts from the same data
        copy = str(Path(self.folder, "bench.db"))
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as source, sqlite3.connect(copy) as target:
            source.backup(target)
        self.port, self.root, self.path = port, root, copy
        self.process = subprocess.Popen([sys.executable, __file__, "serve", root, copy, str(port), *(["--sync"] if sync else [])],
                                        stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": ""})
        self.tokens = json.loads(self.process.stdout.readline())
        for _ in range(300):
            try:
                if self.get("api/health")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)

    def get(self, path: str, user: int = 0, connection: http.client.HTTPConnection | None = None) -> tuple[int, bytes, float]:
        """Status, body as it travels, seconds."""
        c, start = connection or http.client.HTTPConnection("127.0.0.1", self.port, timeout=PATIENCE), time.perf_counter()
        c.request("GET", f"/{path}", headers={"Cookie": f"support-tide={self.tokens[user]}", "Accept-Encoding": "gzip"})
        r = c.getresponse()
        return r.status, (body := r.read()) and body, time.perf_counter() - start

    def touch(self) -> None:
        """A change in the database, like that of every sync: the answers already calculated are no longer good."""
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT OR REPLACE INTO sync_state VALUES ('bench', 1)")
        c.close()

    def used(self) -> tuple[float, int]:
        """Seconds of processor so far, and the highest memory in MB."""
        fields = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()
        memory = re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{self.process.pid}/status").read_text())
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), int(memory[1]) // 1024

    def close(self) -> None:
        self.process.kill()  # not terminate: it would wait for the requests still running
        self.process.wait()
        shutil.rmtree(self.folder)


# --- the requests of the pages ----------------------------------------------------------
def url(endpoint: str, **params) -> str:
    params = {k.rstrip("_"): v for k, v in params.items() if v is not None}
    return f"api/{endpoint}" + (f"?{urlencode(params, safe=',')}" if params else "")


def day(n: int) -> str:
    return DAYS[n].date().isoformat()


PERIODS = {"day": (day(0), day(0), "day"), "week": ("2026-12-21", "2026-12-24", "day"), "month": ("2026-12-01", "2026-12-24", "day"),
           "year": ("2026-01-01", "2026-12-24", "month")}
FRAME = ["api/status", "api/agents", "api/groups"]


def activity(period: str, agents: str | None = None) -> list[list[str]]:
    """The requests of the page, as the browser makes them: those of the second list wait for the first."""
    a, b, g = PERIODS[period]
    span = {"from_": a, "to": b}
    page = [*FRAME, "api/waiting", url("work", **span, granularity=g), url("handovers", **span), url("heatmap", **span, metric="taken", agents=agents)]
    if a == b:
        return [[*page, url("today", date=a, agents=agents)], [url("work/long", **span, agents=agents)]]
    return [[*page, url("global", **span, granularity=g, metric="worked", agents=agents)], [url("work/long", **span, agents=agents)]]


def agent(period: str, id: int) -> list[list[str]]:
    a, b, g = PERIODS[period]
    span = {"from_": a, "to": b}
    return [[*FRAME, url("work", **span, granularity=g), url("work/tickets", **span, agent=id), url("heatmap", **span, metric="taken", agents=id), url("handovers", **span)]]


def open_page(server: Server, user: int, page: list[list[str]], seen: list) -> None:
    """Six connections, like a browser."""
    local, start = threading.local(), time.perf_counter()

    def one(path: str) -> None:
        began = time.perf_counter()
        for _ in range(2):  # a connection left idle may have been closed: like a browser, it tries again
            if not hasattr(local, "c"):
                local.c = http.client.HTTPConnection("127.0.0.1", server.port, timeout=PATIENCE)
            try:
                status, body, _ = server.get(path, user, local.c)
                break
            except OSError as e:
                status, body = type(e).__name__, b""
                del local.c
                if isinstance(e, TimeoutError):
                    break
        seconds = time.perf_counter() - began
        seen.append((path.split("?")[0], status, seconds, len(body)))  # pyright: ignore[reportPossiblyUnboundVariable]: the loop always sets them
    with ThreadPoolExecutor(6) as pool:
        for wave in page:
            list(pool.map(one, wave))
    seen.append(("page", 200, time.perf_counter() - start, 0))


def together(server: Server) -> list:
    """The worst case: everyone opens Activity on the year at the same moment."""
    seen: list = []
    with ThreadPoolExecutor(USERS) as pool:
        list(pool.map(lambda u: open_page(server, u, activity("year"), seen), range(USERS)))
    return seen


def normal(server: Server, seconds: float = 20) -> list:
    """Everyone on a different page and period, reading for a few seconds in between."""
    seen: list = []

    def person(u: int) -> None:
        r, end = random.Random(u), time.monotonic() + seconds
        time.sleep(r.uniform(0, 2))
        while time.monotonic() < end:
            period, who = r.choices(list(PERIODS), (6, 2, 2, 1))[0], r.choice(AGENTS)
            kind = r.random()
            page = activity(period, str(who) if r.random() < .3 else None) if kind < .6 else agent(period, who) if kind < .85 else [[*FRAME, "api/waiting"]]
            open_page(server, u, page, seen)
            time.sleep(r.uniform(.5, 3))
    with ThreadPoolExecutor(USERS) as pool:
        list(pool.map(person, range(USERS)))
    return seen


SINGLE = {"status": "api/status", "agents": "api/agents", "waiting": "api/waiting", "me": "api/me",
          **{f"{name} {p}": url(e, from_=PERIODS[p][0], to=PERIODS[p][1], **extra) for p in ("day", "month", "year") for name, e, extra in (
              ("work", "work", {}), ("handovers", "handovers", {}), ("long", "work/long", {}), ("heatmap", "heatmap", {"metric": "taken"}),
              ("global", "global", {"metric": "worked"}), ("tickets", "work/tickets", {"agent": AGENTS[0]}))},
          "today": url("today", date=day(0)),
          "csv year": url("export.csv", from_="2026-01-01", to="2026-12-24", metric="worked")}


# --- comparisons ----------------------------------------------------------------------
def answers(root: str, path: str, out: str, port: str = "8101") -> None:
    """Without the sync, so the data stays still. Also with agents that do not exist and with the bot."""
    server, r, lines = Server(root, path, int(port), sync=False), random.Random(7), []
    everyone = [a["id"] for a in json.loads(plain(server.get("api/agents")[1]))]
    days = [(END - timedelta(days=n)).date().isoformat() for n in range(240)]
    paths = ["api/agents", "api/groups", "api/waiting", "api/calendar?year=2026"]
    for _ in range(140):
        a, b = sorted(r.sample(days, 2)) if r.random() < .6 else [r.choice(days)] * 2
        who = r.choice([None, None, str(r.choice(everyone)), ",".join(map(str, r.sample(everyone, min(4, len(everyone))))), "1", f"{BOT},{everyone[0]}"])
        span, g, m = {"from_": a, "to": b}, r.choice(("day", "week", "month")), r.choice(("taken", "old", "worked", "replies"))
        paths += [url("work", **span, granularity=g, agents=who), url("work/tickets", **span, agent=r.choice(everyone)), url("work/long", **span, agents=who),
                  url("handovers", **span), url("heatmap", **span, metric=r.choice((m, "created")), agents=who), url("today", date=a, agents=who),
                  url("global", **span, granularity=g, metric=m, agents=who), url("export.csv", **span, granularity=g, metric=m, agents=who)]
    for p in paths:
        status, body, _ = server.get(p)
        lines.append(f"{status} {p} {plain(body).decode('utf-8-sig')}")
    server.close()
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(lines)} answers in {out}, not 200: {sum(not line.startswith('200') for line in lines)}")


def plain(body: bytes) -> bytes:
    return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body


def weight(server: Server) -> dict[str, float]:
    """KB of the interface as they travel: everything, and only what the first page loads."""
    dist = Path(server.root, "frontend", "dist")
    size = lambda p: len(server.get(p)[1]) / 1024
    files = [f"assets/{f.name}" for f in (dist / "assets").glob("*")] if dist.is_dir() else []
    first = re.findall(r"assets/[\w.-]+", (dist / "index.html").read_text()) if files else []
    return {"interface, all (KB)": sum(map(size, files)), "interface, first files (KB)": sum(map(size, set(first)))}


def writes(root: str, path: str) -> float:
    """Seconds to save 500 tickets of the list and the messages of 300, as in a busy sync."""
    code = ("import sys, time; sys.argv = ['x']; sys.path.insert(0, %r); import bench; from zoneinfo import ZoneInfo\n"
            "db = bench.load(%r, %r).db; tz = ZoneInfo('Europe/Rome'); conn = db.connect(%r)\n"
            "data = [bench.made_up(bench.FIRST + i * 7) for i in range(500)]; start = time.perf_counter()\n"
            "db.upsert_tickets(conn, [t for t, _ in data], tz)\n"
            "for t, m in data[:300]: db.replace_conversations(conn, t['id'], m, tz, t['updated_at'])\n"
            "print(time.perf_counter() - start)")
    with tempfile.TemporaryDirectory(prefix="bench-") as folder:
        copy = shutil.copy(path, Path(folder, "bench.db"))
        done = subprocess.run([sys.executable, "-c", code % (str(Path(__file__).parent), root, str(copy), str(copy))], capture_output=True, text=True, check=True)
    return float(done.stdout)


def compare(a: tuple[str, str], b: tuple[str, str], part: str, repeat: int, rounds: int, out: str | None) -> None:
    results: dict[str, tuple[list, list]] = {}
    problems: tuple[list, list] = ([], [])
    versions = (a, b)

    def add(name: str, side: int, value: float) -> None:
        results.setdefault(name, ([], []))[side].append(value)

    if part == "single":  # one request at a time, without the sync
        servers = [Server(*v, 8101 + i, sync=False) for i, v in enumerate(versions)]
        for name, path in SINGLE.items():
            stop = time.monotonic() + 15
            for i in range(repeat + 2):
                if i > 6 and time.monotonic() > stop:  # the slowest ones: fewer times, but at least 5
                    break
                for side in (0, 1) if i % 2 else (1, 0):
                    servers[side].touch()
                    status, _, seconds = servers[side].get(path)
                    if status != 200:
                        problems[side].append((path, status))
                    if i > 1:  # the first two warm up
                        add(f"{name} (ms)", side, seconds * 1000)
        for side in (0, 1):
            for name, kb in weight(servers[side]).items():
                add(name, side, kb)
            add("database (MB)", side, Path(versions[side][1]).stat().st_size / 2**20)
            servers[side].close()
    for i in range(rounds if part != "single" else 0):
        for side in (0, 1) if i % 2 else (1, 0):  # one server at a time, or they would share the processors
            if part == "writes":
                add("save 500 tickets and 300 conversations (ms)", side, writes(*versions[side]) * 1000)
                continue
            server = Server(*versions[side], 8101 + side)
            before, start = server.used()[0], time.monotonic()
            seen = (together if part == "together" else normal)(server)
            for path, status, seconds, _ in seen:
                if status != 200:
                    problems[side].append((path, status))
                add(f"{path} (ms)", side, seconds * 1000)
                if path != "page":
                    add("all requests (ms)", side, seconds * 1000)
            add("processor per request (ms)", side, (server.used()[0] - before) / len(seen) * 1000)
            add("requests per second", side, len(seen) / (time.monotonic() - start))
            add("memory, highest (MB)", side, server.used()[1])
            server.close()

    p95 = lambda v: quantiles(v, n=20)[18] if len(v) > 1 else v[0]
    print(f"{'':58}{'A median':>10}{'p95':>9}{'B median':>11}{'p95':>9}{'change':>9}{'n':>6}")
    for name, (x, y) in sorted(results.items()):
        print(f"{name:58}{median(x):>10.1f}{p95(x):>9.1f}{median(y):>11.1f}{p95(y):>9.1f}{(median(y) / median(x) - 1) * 100 if median(x) else 0:>+8.0f}%{len(x):>6}")
    print("errors A:", problems[0][:10], len(problems[0]), "· errors B:", problems[1][:10], len(problems[1]))
    if out:
        Path(out).write_text(json.dumps({"results": results, "problems": problems}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("data", "answers", "compare", "serve"))
    parser.add_argument("args", nargs="+")
    parser.add_argument("--scale", type=float, default=10)
    parser.add_argument("--repeat", type=int, default=30)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--part", choices=("single", "together", "normal", "writes"), default="single")
    parser.add_argument("--out")
    parser.add_argument("--sync", action="store_true")
    o = parser.parse_args()
    if o.command == "data":
        make_data(*o.args, scale=o.scale)
    elif o.command == "answers":
        answers(*o.args)
    elif o.command == "serve":
        serve(o.args[0], o.args[1], int(o.args[2]), o.sync)
    else:
        compare((o.args[0], o.args[1]), (o.args[2], o.args[3]), o.part, o.repeat, o.rounds, o.out)
