# Tests must never touch the real DB, log or configuration in ./data and ./.env
import dataclasses
import os
import tempfile
from datetime import timedelta

_tmp = tempfile.TemporaryDirectory(prefix="support-tide-test-")  # deleted at the end
os.environ["DB_PATH"] = os.path.join(_tmp.name, "test.db")
os.environ["FRESHDESK_DOMAIN"] = ""
os.environ["FRESHDESK_API_KEY"] = ""
os.environ["AGENT_SEARCH_TERMS"] = ""
os.environ["BOT_AGENT_IDS"] = ""
os.environ["ADMIN_PASSWORD"] = ""
os.environ["ALLOWED_HOSTS"] = "testserver, dash.example.it"  # testserver is the name TestClient uses

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _fast_limiter():
    # in tests no waiting between the (simulated) requests
    from app import auth, sync
    from app.freshdesk import limiter
    limiter.configure(1_000_000, 40, 10, max_block=30.0)
    limiter.total = limiter.remaining = limiter.window_start = limiter.window_end = limiter.paused_until = None
    limiter.on_change = limiter.off_hours = None
    limiter.sync_percent = 0
    limiter.sublimit = limiter.observed_at = None
    limiter.refused = False
    limiter._clock_ahead = timedelta(0)
    limiter.slow_interval = None
    limiter._next = limiter._last_mono = 0.0     # some tests have a clock of their own
    limiter.stop_requested = False
    sync._failed.clear()
    auth._failures.clear()
    yield


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    """The app's settings with an empty database, only for this test."""
    from app import main
    s = dataclasses.replace(main.settings, db_path=tmp_path / "t.db")
    monkeypatch.setattr(main, "settings", s)
    return s


def logged_in(name="Boss", admin=True, must_change=False):
    """A browser where the user is already signed in. The password is not needed: hashing it is slow on purpose."""
    from app import auth, db, main
    with main._conn() as conn:
        user = db.find_user(conn, name) or db.create_user(conn, name, "-", admin, must_change)
        token = auth.new_session(conn, user["id"])
    # the cookie name depends on the address opened, and the tests use several
    return TestClient(main.app, headers={"cookie": f"{auth.LOCAL_COOKIE}={token}; __Host-{auth.LOCAL_COOKIE}={token}"})


@pytest.fixture()
def client(settings):
    return logged_in()  # without "with": the sync loop does not start


@pytest.fixture()
def no_network(monkeypatch):
    """For local-only functions: any request to Freshdesk makes the test fail."""
    from app import freshdesk

    def fail(*a, **kw):
        raise AssertionError("this function must never call Freshdesk")
    monkeypatch.setattr(freshdesk.FreshdeskClient, "_get", fail)
    monkeypatch.setattr(freshdesk, "make_http_client", fail)
