import json
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from app import db, freshdesk, sync
from app.config import get_settings
from app.freshdesk import FreshdeskClient, QuotaPaused, RateLimiter, StopRequested, limiter


def _headers(remaining, total=3000, minutes_left=30):
    end = datetime.now(timezone.utc) + timedelta(minutes=minutes_left)
    return httpx.Headers({
        "x-ratelimit-total": str(float(total)), "x-ratelimit-remaining": str(float(remaining)),
        "x-ratelimit-account-total": str(total), "x-ratelimit-account-remaining": str(remaining),
        "x-ratelimit-account-window-end-at": end.isoformat(),
    })


@pytest.fixture()
def sleeps(monkeypatch):
    """The waits requested, without really waiting."""
    calls = []
    monkeypatch.setattr(RateLimiter, "sleep", lambda self, s: calls.append(s))
    return calls


def test_observe_reads_account_quota_without_slowing_down(sleeps):
    rl = RateLimiter(per_minute=1_000_000, reserve_percent=40)
    seen = []
    rl.on_change = seen.append
    rl.observe(_headers(2029))
    snap = rl.snapshot()
    assert snap["total"] == 3000 and snap["remaining"] == 2029 and snap["reserve"] == snap["stop"] == 1200
    assert snap["window_end"] is not None and snap["slow_interval"] is None
    assert seen and seen[-1]["remaining"] == 2029
    rl.wait()                                            # far from the reserve
    assert rl.slow_interval is None and sum(sleeps) < 0.01


def test_slowdown_spreads_remaining_budget_until_window_end(sleeps):
    rl = RateLimiter(per_minute=1_000_000, reserve_percent=40)
    rl.max_block = float("inf")
    rl.observe(_headers(1200 + 300, minutes_left=30))   # 300 above the reserve, < 25% of 1800
    rl.wait()                                            # first request: starts at once
    rl.wait()                                            # then one every ~1800s/300 = 6s
    assert rl.slow_interval == pytest.approx(6, abs=0.5)
    assert sleeps and sleeps[-1] == pytest.approx(6, abs=0.5)


def test_reserve_reached_server_mode_pauses_without_requests(sleeps):
    rl = RateLimiter(per_minute=1_000_000, reserve_percent=40)
    rl.observe(_headers(1200, minutes_left=20))
    with pytest.raises(QuotaPaused) as e:
        rl.wait()
    assert e.value.resume_at > datetime.now(timezone.utc) + timedelta(minutes=19)
    assert rl.snapshot()["paused_until"] is not None
    assert sleeps == []
    rl.configure(1_000_000, 41)                          # still not enough
    with pytest.raises(QuotaPaused):
        rl.wait()
    rl.configure(1_000_000, 30)                          # lowered from the page: it resumes now, not at the next hour
    rl.wait()
    assert rl.snapshot()["paused_until"] is None
    rl.paused_until, rl.refused = e.value.resume_at, True
    rl.configure(1_000_000, 10)                          # Freshdesk refused: that does not depend on the reserve
    with pytest.raises(QuotaPaused):
        rl.wait()


@pytest.mark.parametrize("off, remaining", [(False, 1100), (True, 300)])    # off hours the reserve drops to 10%
def test_reserve_reached_backfill_mode_waits_for_next_window(sleeps, off, remaining):
    rl = _off_hours_limiter(remaining, 10, off)
    rl.wait()
    assert sleeps and sleeps[0] == pytest.approx(600, abs=5)
    assert rl.remaining is None                          # new window: read again from the response


def _off_hours_limiter(remaining, minutes_left, off=True):
    rl = RateLimiter(per_minute=1_000_000, reserve_percent=40)
    rl.max_block = float("inf")
    rl.off_hours = lambda now: off
    rl.observe(_headers(remaining, minutes_left=minutes_left))
    return rl


@pytest.mark.parametrize("minutes_left, reserve", [(60, 1200), (30, 600), (15, 300), (2, 300)])
def test_off_hours_reserve_shrinks_towards_window_end(minutes_left, reserve):
    snap = _off_hours_limiter(2500, minutes_left).snapshot()
    assert snap["reserve"] == pytest.approx(reserve, abs=2) and snap["stop"] == 300


@pytest.mark.parametrize("off, low", [(False, 10), (True, 10), (True, 60)])
def test_the_updates_stop_exactly_where_the_page_says(off, low):
    rl = _off_hours_limiter(2500, 40, off)
    rl.off_hours_percent = low
    stop = rl.snapshot()["stop"]
    assert stop == 30 * (low if off else 40)
    for remaining, stops in ((stop + 1, False), (stop, True)):
        rl.observe(_headers(remaining, minutes_left=40))
        assert (rl._delay(0.0, datetime.now(timezone.utc))[1] is not None) == stops


def test_the_part_kept_off_hours_is_chosen(sleeps):
    rl = _off_hours_limiter(2500, 10)
    rl.off_hours_percent = 25
    assert rl.reserve() == 750
    rl.off_hours_percent = 60                            # more than in working hours: fixed, and it slows down before it
    rl.observe(_headers(1900, minutes_left=10))
    rl.wait()
    assert rl.reserve() == 1800 and rl.slow_interval == pytest.approx(6, abs=0.5)


@pytest.mark.parametrize("off, waits", [(True, False), (False, True)])
def test_the_lower_limits_follow_the_same_reserve(off, waits):
    rl = _off_hours_limiter(2500, 10, off)               # 10% off hours, 40% in working hours
    rl.sublimit = (100, 45, datetime.now(timezone.utc) + timedelta(seconds=20))
    assert (rl._sublimit_delay(0.0, datetime.now(timezone.utc)) > 0) == waits
    rl.sublimit = (100, 10, rl.sublimit[2])
    assert rl._sublimit_delay(0.0, datetime.now(timezone.utc)) > 20


def test_reserve_uses_window_start_header():
    rl = _off_hours_limiter(2500, 30)
    rl.window_start = rl.window_end - timedelta(hours=2)
    assert rl.reserve() == pytest.approx(300, abs=2)


def test_reserve_stays_fixed_in_work_hours():
    assert _off_hours_limiter(2500, 10, off=False).reserve() == 1200


def test_off_hours_waits_only_until_reserve_frees_a_credit(sleeps):
    rl = _off_hours_limiter(590, 30)                     # reserve 600, one credit freed every 3s
    rl.wait()
    assert sleeps == [pytest.approx(33, abs=1)]
    assert rl.remaining == 590 and rl.paused_until is None
    assert rl.slow_interval == pytest.approx(3)
    rl.max_block = 30.0                                  # server: it skips this cycle, not the whole hour
    with pytest.raises(QuotaPaused):
        rl.wait()
    assert rl.paused_until is None
    rl.observe(_headers(715))                            # above the reserve: the updates go on, like the import
    rl.wait()
    assert sum(sleeps[1:]) < 0.01


@pytest.mark.parametrize("off, minutes_left, reserve", [(False, 40, 1200), (True, 30, 600), (True, 5, 300)])
def test_the_import_stops_before_and_the_updates_go_on(sleeps, off, minutes_left, reserve):
    backfill, server = (_off_hours_limiter(reserve + 299, minutes_left, off) for _ in range(2))
    backfill.sync_percent = 10
    server.max_block = 30.0
    backfill.wait()
    assert sleeps                                        # 300 more than the server
    sleeps.clear()
    server.wait()
    assert sum(sleeps) < 0.01


def test_with_a_very_high_reserve_the_import_still_starts(sleeps):
    rl = _off_hours_limiter(2900, 40, off=False)
    rl.reserve_percent, rl.sync_percent = 90, 10
    rl.wait()
    assert sum(sleeps) < 0.01 and rl._sync_part() == 150


@pytest.mark.parametrize("off", [False, True])
@pytest.mark.parametrize("part, remaining, stops", [(0, 1, False), (0, 0, True), (10, 301, False), (10, 300, True)])
def test_with_nothing_to_keep_free_only_a_finished_quota_stops_it(off, part, remaining, stops):
    rl = _off_hours_limiter(remaining, 30, off)
    rl.reserve_percent, rl.off_hours_percent, rl.sync_percent = 0, 0, part      # the import still leaves its 10%
    assert rl.snapshot()["reserve"] == 0
    assert (rl._delay(0.0, datetime.now(timezone.utc))[1] is not None) == stops


def test_server_and_import_do_not_replace_each_other_in_the_page():
    conn = db.connect(":memory:")
    server, backfill = RateLimiter(), RateLimiter()
    backfill.sync_percent = 10
    server.observe(_headers(1100))
    with pytest.raises(QuotaPaused):
        server.wait()
    backfill.observe(_headers(715))
    for _ in range(2):
        sync._save_quota(conn, server.snapshot())
        sync._save_quota(conn, backfill.snapshot(), importing=True)
        saved = json.loads(db.get_state(conn, "api_quota"))
        assert saved["remaining"] == 715                 # the newest reading
        assert saved["paused_until"] and saved["import"] == {"paused_until": None, "refused": False, "slow_interval": None, "sync_part": 300}


@pytest.mark.parametrize("total, seconds, sublimit, ahead", [
    (3000, 3600, None, 0), (100, 60, 40, 0), (400, 60, 100, 0), (700, 60, 200, 0), (100, 60, None, 90), (100, 60, None, -90)])
def test_the_import_is_never_refused_whatever_the_limit(monkeypatch, total, seconds, sublimit, ahead):
    """A Freshdesk that enforces the limits of the documentation, per hour or per minute. `ahead`: how wrong our clock is."""
    start = datetime(2026, 12, 28, 9, tzinfo=timezone.utc)
    clock, used, sub_used, refused, lowest = [0.0], {}, {}, [], []

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return start + timedelta(seconds=clock[0] + ahead)

    def pause(seconds):
        clock[0] += seconds

    def window(length):
        n = int(clock[0] // length)
        return n, {"start-at": (start + timedelta(seconds=n * length)).isoformat(), "end-at": (start + timedelta(seconds=(n + 1) * length)).isoformat()}

    def handler(request):
        headers = {"date": format_datetime(start + timedelta(seconds=int(clock[0])), usegmt=True)}
        for kind, limit, length, count in (("account", total, seconds, used), ("sublimit", sublimit, 60, sub_used)):
            if limit:
                n, ends = window(length)
                count[n] = count.get(n, 0) + 1
                lowest.append((limit - count[n]) / limit)
                headers |= {f"x-ratelimit-{kind}-total": str(limit), f"x-ratelimit-{kind}-remaining": str(max(0, limit - count[n])),
                            **{f"x-ratelimit-{kind}-window-{k}": v for k, v in ends.items()}}
                if count[n] > limit:
                    refused.append(kind)
                    return httpx.Response(429, headers={**headers, "retry-after": "34"}, json={})
        return httpx.Response(200, headers=headers, json=[])
    monkeypatch.setattr(freshdesk, "datetime", Now)
    monkeypatch.setattr(freshdesk.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(RateLimiter, "sleep", lambda self, s: pause(s))
    rl = RateLimiter(per_minute=96, reserve_percent=40)
    rl.sync_percent, rl.max_block = 10, float("inf")
    monkeypatch.setattr(freshdesk, "limiter", rl)
    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    done = 0
    while clock[0] < 3600:
        client.list_conversations(1)
        done += 1
    assert not refused and min(lowest) >= 0.49      # the reserve and the part of the updates are left free
    assert done >= min(1400, (sublimit or 99) * 0.4 * 60)   # and it does not stand still


def test_the_quota_is_saved_apart_from_the_writes_of_the_sync(settings):
    """"Refresh agents" saves it from another thread: on the same connection it would end up in the transaction of the sync."""
    conn = db.connect(settings.db_path)
    save = sync._quota_saver(settings, False)
    conn.execute("BEGIN")
    db.get_state(conn, "api_quota")
    save(RateLimiter().snapshot())
    conn.rollback()
    assert db.get_state(conn, "api_quota")


def test_a_change_of_the_limit_is_noticed(caplog):
    conn = db.connect(":memory:")
    now = datetime.now(timezone.utc)

    def answer(total, seconds):
        rl = RateLimiter()
        rl.observe(httpx.Headers({"x-ratelimit-account-total": str(total), "x-ratelimit-account-remaining": "90",
                                  "x-ratelimit-account-window-start-at": now.isoformat(),
                                  "x-ratelimit-account-window-end-at": (now + timedelta(seconds=seconds)).isoformat()}))
        sync._save_quota(conn, rl.snapshot())
        return json.loads(db.get_state(conn, "api_quota")).get("changed")
    assert answer(3000, 3600) is None and answer(3000, 3600) is None
    assert answer(400, 60).items() >= {"total": 3000, "window_seconds": 3600}.items()
    assert answer(400, 60)["total"] == 3000 and caplog.text.count("changed the API limit") == 1


def test_expired_window_does_not_block(sleeps):
    rl = RateLimiter(per_minute=1_000_000, reserve_percent=40)
    rl.observe(_headers(0, minutes_left=-1))
    rl.wait()
    assert sum(sleeps) < 0.01


def test_429_with_long_retry_after_pauses_in_server_mode(sleeps):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"retry-after": "1800"}, json={})
    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(handler))
    for _ in range(3):      # later cycles ask nothing: the 429 response does not carry the quota
        with pytest.raises(QuotaPaused):
            client.get_me()
    assert len(calls) == 1 and sleeps == []


def test_a_short_refusal_is_shown_while_it_lasts(monkeypatch):
    shown, answers = [], [httpx.Response(200, json={}), httpx.Response(429, headers={"retry-after": "20"}, json={})]
    monkeypatch.setattr(RateLimiter, "sleep", lambda self, s: s > 1 and shown.append(self.snapshot()))
    limiter.on_change = shown.append
    FreshdeskClient("x", "k", transport=httpx.MockTransport(lambda r: answers.pop())).get_me()
    assert shown and all(s["refused"] and s["paused_until"] for s in shown)
    assert not limiter.snapshot()["refused"] and limiter.paused_until is None


def test_only_a_good_answer_without_the_quota_is_reported(caplog, sleeps):
    limiter.observe(_headers(2000))
    answers = [httpx.Response(200, json={}), httpx.Response(200, headers=_headers(1999), json={}), httpx.Response(502, text="error page")]
    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(lambda r: answers.pop()))
    client.get_me()                                      # the error page, then a good answer
    assert "Freshdesk 502" in caplog.text and "no longer says" not in caplog.text
    client.get_me()
    assert "no longer says" in caplog.text


@pytest.mark.parametrize("asked", ["999999999", "inf"])
def test_an_absurd_retry_after_does_not_stop_everything(sleeps, asked):
    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": asked}, json={})))
    with pytest.raises(QuotaPaused):
        client.get_me()
    assert limiter.paused_until - datetime.now(timezone.utc) <= timedelta(hours=1)


def _fail(error):
    raise error


@pytest.mark.parametrize("first, wait", [
    (lambda: httpx.Response(429, headers={"retry-after": "5"}, json={}), 5),
    (lambda: httpx.Response(502), 1),
    (lambda: _fail(httpx.ReadTimeout("no network")), 1),
])
def test_temporary_failures_wait_and_retry(sleeps, first, wait):
    responses = iter([first, lambda: httpx.Response(200, json={"id": 1})])
    client = FreshdeskClient("x", "k", transport=httpx.MockTransport(lambda r: next(responses)()))
    assert client.get_me() == {"id": 1}
    assert wait in sleeps


def test_requests_are_spaced_by_the_per_minute_cap(sleeps):
    rl = RateLimiter(per_minute=60, reserve_percent=40)
    rl.wait()
    rl.wait()
    assert sleeps == [pytest.approx(1, abs=0.1)]


@pytest.mark.parametrize("given, used", [("0", 0), ("25", 25), ("-5", 0), ("95", 90)])
def test_settings_keep_the_chosen_reserve_and_read_every_bot(monkeypatch, given, used):
    monkeypatch.setenv("QUOTA_RESERVE_PERCENT", given)
    monkeypatch.setenv("QUOTA_RESERVE_OFF_HOURS", given)
    monkeypatch.setenv("BOT_AGENT_IDS", "1, 2")
    s = get_settings()
    assert s.quota_reserve_percent == used and s.quota_reserve_off_hours == used and s.bot_agent_ids == [1, 2]


def test_server_shutdown_interrupts_a_long_wait():
    rl, stopped = RateLimiter(), threading.Event()

    def sync():
        with pytest.raises(StopRequested):
            rl.sleep(30)
        stopped.set()
    threading.Thread(target=sync, daemon=True).start()
    time.sleep(0.1)
    rl.stop_requested = True        # like lifespan: no signal in the waiting thread
    assert stopped.wait(3)


def test_status_api_exposes_quota(client, settings):
    conn = db.connect(settings.db_path)
    rl = RateLimiter(reserve_percent=40)
    rl.observe(_headers(1500))
    db.set_state(conn, "api_quota", json.dumps(rl.snapshot()))
    q = client.get("/api/status").json()["api_quota"]
    assert q["remaining"] == 1500 and q["total"] == 3000 and q["reserve"] == 1200
    rl.observe(_headers(100, minutes_left=-1))           # window expired: the quota is full again
    db.set_state(conn, "api_quota", json.dumps({
        **rl.snapshot(), "window_end": rl.window_end.isoformat(), "reserve": 300}))   # lower off hours
    q = client.get("/api/status").json()["api_quota"]
    assert q["remaining"] == 3000 and q["reserve"] == 1200
    db.set_state(conn, "api_quota", json.dumps({"total": 3000, "remaining": 2000, "reserve": 1200, "reserve_percent": 40}))
    assert client.get("/api/status").json()["api_quota"]["stop"] == 1200     # saved by 0.5.1, which did not have it
    conn.close()
