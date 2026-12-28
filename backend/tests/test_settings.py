"""Settings saved from the page: they win over .env, encrypted API key, refused values."""
import logging
import stat
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import backfill_job, config, db, freshdesk, main, secret
from app.freshdesk import FreshdeskClient, FreshdeskError, QuotaPaused, make_http_client

KEY = "secret-test-key"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SYNC_SECONDS", "90")
    monkeypatch.setenv("BOT_AGENT_IDS", "7")
    monkeypatch.setattr(main, "check_key", lambda domain, key: 200)


def put(client, status=200, **changes):
    r = client.put("/api/settings", json=changes)
    assert r.status_code == status, r.text
    return r.json()


def reloaded(settings):
    """As after a restart, or in the import process."""
    with main._conn() as conn:
        return config.from_saved(config.read_saved(conn), settings.db_path)


def test_page_wins_over_env_and_env_over_default(client, settings, no_network):
    s = put(client, SYNC_SECONDS=300, BOT_AGENT_IDS=[], MAX_REQUESTS_PER_MINUTE=50)
    assert s["saved"] == ["BOT_AGENT_IDS", "MAX_REQUESTS_PER_MINUTE", "SYNC_SECONDS"]
    assert (s["values"]["SYNC_SECONDS"], s["defaults"]["SYNC_SECONDS"]) == (300, 90)
    assert s["values"]["BOT_AGENT_IDS"] == [] and s["defaults"]["BOT_AGENT_IDS"] == [7]    # emptied: it still wins
    assert reloaded(settings) == main.settings and main.settings.db_path == settings.db_path

    s = put(client, QUOTA_RESERVE_PERCENT=0, QUOTA_RESERVE_OFF_HOURS=0)     # 0 is a choice, not a missing value
    assert (s["values"]["QUOTA_RESERVE_PERCENT"], s["values"]["QUOTA_RESERVE_OFF_HOURS"]) == (0, 0)
    assert (s["defaults"]["QUOTA_RESERVE_PERCENT"], s["defaults"]["QUOTA_RESERVE_OFF_HOURS"]) == (40, 10)
    assert reloaded(settings) == main.settings
    put(client, QUOTA_RESERVE_PERCENT=None, QUOTA_RESERVE_OFF_HOURS=None)
    assert (main.settings.quota_reserve_percent, main.settings.quota_reserve_off_hours) == (40, 10)

    s = put(client, SYNC_SECONDS=None, MAX_REQUESTS_PER_MINUTE=None)        # the entries not sent stay
    assert s["saved"] == ["BOT_AGENT_IDS"]
    assert s["values"]["SYNC_SECONDS"] == 90 and s["values"]["MAX_REQUESTS_PER_MINUTE"] == 120


def test_load_settings_reads_the_saved_ones(client, settings, monkeypatch):
    put(client, SYNC_SECONDS=300)
    monkeypatch.setenv("DB_PATH", str(settings.db_path))
    assert config.load_settings().sync_seconds == 300
    # started by a user who does not own the folder, as with a new installation: it says what to do
    monkeypatch.setattr(config.os, "access", lambda path, mode: path != settings.db_path.parent)
    with pytest.raises(SystemExit, match=f"Cannot write to {settings.db_path.parent}: it must belong to user"):
        config.load_settings()


def test_api_key_is_never_shown_nor_stored_in_clear(client, settings, caplog):
    with caplog.at_level(logging.DEBUG):
        s = put(client, FRESHDESK_DOMAIN="https://mycompany.freshdesk.com/", FRESHDESK_API_KEY=f" {KEY} ")
    assert main.settings.api_key == KEY and main.settings.domain == "mycompany" and main.settings.configured
    assert reloaded(settings).api_key == KEY
    assert s["values"]["FRESHDESK_API_KEY"] is True and s["defaults"]["FRESHDESK_API_KEY"] is False
    assert KEY not in client.get("/api/settings").text and KEY not in caplog.text
    files = [p for p in settings.db_path.parent.iterdir() if p.is_file()]
    assert files and not [p.name for p in files if KEY.encode() in p.read_bytes()]     # -wal too
    assert stat.S_IMODE(settings.db_path.with_name("t.db.key").stat().st_mode) == 0o600


@pytest.mark.parametrize("broken", [None, b"", b"not valid"])
def test_database_without_its_secret_uses_the_env_key(client, settings, monkeypatch, broken):
    put(client, FRESHDESK_DOMAIN="mycompany", FRESHDESK_API_KEY=KEY)
    path = settings.db_path.with_name("t.db.key")
    path.unlink() if broken is None else path.write_bytes(broken)
    s = reloaded(settings)
    assert not s.configured and s.saved == ["FRESHDESK_DOMAIN"]
    monkeypatch.setenv("FRESHDESK_API_KEY", "the-env-one")
    assert reloaded(settings).api_key == "the-env-one"
    put(client, FRESHDESK_API_KEY=KEY)      # entered again
    assert reloaded(settings).api_key == KEY


def test_the_previous_key_is_lost_only_after_the_new_one_is_saved(client, settings, monkeypatch):
    def fail(*a):
        raise RuntimeError("disk full, or power cut")

    def saved_token():
        with main._conn() as conn:
            return config.read_saved(conn)["FRESHDESK_API_KEY"]
    put(client, FRESHDESK_DOMAIN="mycompany", FRESHDESK_API_KEY="before")
    old = saved_token()
    for where, name, now in ((main.json, "dumps", "before"), (db, "set_bots", "before"), (main, "from_saved", KEY)):     # before, during and right after the save
        with monkeypatch.context() as m:
            m.setattr(where, name, fail)
            with pytest.raises(RuntimeError):
                main.api_settings_save(main.SettingsIn.model_validate({"FRESHDESK_API_KEY": KEY}))
        assert reloaded(settings).api_key == now
    assert saved_token() != old and secret.decrypt(settings.db_path, old) is None       # the current secret does not open the old copies
    assert [p.name for p in settings.db_path.parent.glob("*.key*")] == ["t.db.key"]

    other = settings.db_path.with_name("other.db")      # another database in the same folder has its own secret
    assert secret.decrypt(other, secret.encrypt(other, "other")) == "other" and reloaded(settings).api_key == KEY


def test_domain_and_timezone_are_locked_once_there_are_tickets(client, settings, monkeypatch):
    with main._conn() as conn:
        db.set_state(conn, "tickets_updated_since", "2026-12-24T23:00:00Z")     # first sync failed, e.g. wrong domain
        db.set_state(conn, "complete_since", "2026-12-25")
        db.set_state(conn, "complete_pending", "2026-12-01")
        monkeypatch.setattr(main, "_syncing", True)
        put(client, 409, FRESHDESK_DOMAIN="other")
        monkeypatch.setattr(main, "_syncing", False)
        importing = backfill_job.take_lock(settings)
        put(client, 409, FRESHDESK_DOMAIN="other")
        importing.close()
        assert put(client, FRESHDESK_DOMAIN="other", TIMEZONE="Europe/London")["locked"] == []
        assert db.get_state(conn, "tickets_updated_since") is db.get_state(conn, "complete_pending") is None
        assert db.get_state(conn, "complete_since") is None      # fixed the day after: the day before was never downloaded
        db.upsert_tickets(conn, [{"id": 1, "created_at": "2026-12-16T08:00:00Z"}], settings.tz)
    for change in ({"FRESHDESK_DOMAIN": "third"}, {"TIMEZONE": None}):
        put(client, 409, **change)
    assert put(client, SYNC_SECONDS=60, FRESHDESK_API_KEY=KEY)["locked"] == ["FRESHDESK_DOMAIN", "TIMEZONE"]      # everything else can always change
    assert main.settings.domain == "other" and main.settings.timezone == "Europe/London"
    main.apply_logging(settings)        # the time zone applies to the whole process


def test_the_time_zone_is_suggested_until_someone_chooses_it(client, settings, monkeypatch):
    suggested = lambda: client.get("/api/settings").json()["suggest_timezone"]
    monkeypatch.delenv("TIMEZONE", raising=False)
    assert suggested()
    monkeypatch.setenv("TIMEZONE", "Europe/London")
    assert not suggested()
    monkeypatch.delenv("TIMEZONE")
    assert not put(client, TIMEZONE="Europe/Rome")["suggest_timezone"]      # saved from the page
    assert put(client, TIMEZONE=None)["suggest_timezone"]
    with main._conn() as conn:
        db.upsert_tickets(conn, [{"id": 1, "created_at": "2026-12-16T08:00:00Z"}], settings.tz)
    assert not suggested()      # too late: it is locked
    main.apply_logging(settings)        # the time zone applies to the whole process


def test_a_missing_domain_can_be_set_even_with_tickets(client, settings):
    """Only the data/ folder was copied, without .env."""
    with main._conn() as conn:
        db.upsert_tickets(conn, [{"id": 1, "created_at": "2026-12-16T08:00:00Z", "updated_at": "2026-12-16T08:00:00Z"}], settings.tz)
        db.set_state(conn, "tickets_updated_since", "2026-12-16T08:00:00Z")
        put(client, FRESHDESK_DOMAIN="mycompany")
        assert db.get_state(conn, "tickets_updated_since") == "2026-12-16T08:00:00Z"    # resumes from where it was
    put(client, 409, FRESHDESK_DOMAIN="other")


@pytest.mark.parametrize("name, value", [
    ("FRESHDESK_DOMAIN", "evil.example/x"), ("FRESHDESK_DOMAIN", "evil.example"), ("FRESHDESK_DOMAIN", "a@b"), ("FRESHDESK_DOMAIN", ""),
    ("FRESHDESK_DOMAIN", "a.freshdesk.com.evil.example"),
    ("FRESHDESK_API_KEY", ""), ("FRESHDESK_API_KEY", "two words"),
    ("TICKET_BASE_URL", "javascript:alert(1)"), ("TICKET_BASE_URL", "https://"), ("TICKET_BASE_URL", "//helpdesk.example.com"),
    ("TICKET_BASE_URL", "support@example.com"), ("TICKET_BASE_URL", "help desk.example.com"), ("TIMEZONE", "Europe/Roma"), ("TIMEZONE", ""),
    ("HOLIDAYS", "france"), ("HOLIDAYS", "06-29"), ("HOLIDAYS", ""), ("WORKDAYS", []), ("WORKDAYS", ["monday"]),
    ("WORK_HOURS", "7-7"), ("WORK_HOURS", "7-25"), ("WORK_HOURS", "7"), ("WORK_HOURS", ""),
    ("SYNC_SECONDS", 5), ("QUOTA_RESERVE_PERCENT", -1), ("QUOTA_RESERVE_PERCENT", 91), ("QUOTA_RESERVE_OFF_HOURS", -1), ("QUOTA_RESERVE_OFF_HOURS", 91),
    ("MAX_REQUESTS_PER_MINUTE", 0), ("LOG_LEVEL", "nope"), ("BOT_AGENT_IDS", ["x"]),
    ("DB_PATH", "/tmp/other.db"), ("ALLOWED_HOSTS", "*")])
def test_refused_values(client, name, value):
    before = main.settings
    put(client, 422, **{name: value})
    assert main.settings is before


def test_new_hours_end_our_own_pause_but_not_that_of_freshdesk(client):
    """Whoever adds the night to the off hours expects the updates to resume."""
    later = datetime.now(timezone.utc) + timedelta(minutes=30)
    for refused in (False, True):
        main.limiter.paused_until, main.limiter.refused = later, refused
        assert put(client, WORK_HOURS="22-6")["values"]["WORK_HOURS"] == "22-6" and main.settings.work_hours == (22, 6)
        assert main.limiter.paused_until == (later if refused else None)


@pytest.mark.parametrize("domain", ["mycompany", "mycompany.freshdesk.com", "https://mycompany.freshdesk.com/", "http://mycompany"])
def test_the_key_goes_only_to_freshdesk(client, domain):
    put(client, FRESHDESK_DOMAIN=domain)
    assert make_http_client(main.settings.domain, KEY).base_url.host == "mycompany.freshdesk.com"


@pytest.mark.parametrize("written, address", [
    ("helpdesk.example.com", "https://helpdesk.example.com"), ("helpdesk.example.com:8443/support/", "https://helpdesk.example.com:8443/support"),
    ("https://helpdesk.example.com/", "https://helpdesk.example.com"), ("http://helpdesk.example.com", "http://helpdesk.example.com"),
    ("https://[2001:db8::1]:8443", "https://[2001:db8::1]:8443"), ("", "https://mycompany.freshdesk.com")])
def test_ticket_links_get_a_complete_address(client, monkeypatch, written, address):
    put(client, FRESHDESK_DOMAIN="mycompany")
    assert put(client, TICKET_BASE_URL=written)["values"]["TICKET_BASE_URL"] == address
    assert main._ticket_url(5) == f"{address}/a/tickets/5"
    monkeypatch.setenv("FRESHDESK_DOMAIN", "mycompany")
    for in_env in (written, written.replace("http", "HTTP")):     # nothing checks the .env: capital letters work in a browser
        monkeypatch.setenv("TICKET_BASE_URL", in_env)
        assert config.get_settings().ticket_base_url.lower() == address


@pytest.mark.parametrize("answer, error", [(401, "key_rejected"), (403, "key_not_allowed"), (404, "domain_not_found"), (freshdesk.PARTIAL, "key_sees_part"), (503, "freshdesk_unavailable"), (None, "freshdesk_unavailable")])
def test_key_and_domain_are_tried_before_saving(client, monkeypatch, answer, error):
    tried = []
    assert put(client, 400, FRESHDESK_API_KEY=KEY)["detail"]["code"] == "domain_missing"    # it cannot be tried: not saved
    put(client, FRESHDESK_DOMAIN="mycompany")       # without a key there is nothing to try yet
    monkeypatch.setattr(main, "check_key", lambda *a: tried.append(a) or answer)
    before = main.settings
    r = client.put("/api/settings", json={"FRESHDESK_API_KEY": KEY, "SYNC_SECONDS": 300})
    assert r.status_code in (400, 502) and r.json()["detail"]["code"] == error and KEY not in r.text
    assert tried == [("mycompany", KEY)] and main.settings is before
    put(client, SYNC_SECONDS=300, FRESHDESK_API_KEY=None)       # the others, and going back to .env, do not need Freshdesk
    assert len(tried) == 1
    monkeypatch.setattr(main, "check_key", lambda *a: tried.append(a) or 200)
    put(client, FRESHDESK_API_KEY=KEY)
    put(client, SYNC_SECONDS=120)       # later the saved key stays: it is neither asked for nor tried again
    assert len(tried) == 2 and main.settings.api_key == KEY and main.settings.sync_seconds == 120
    put(client, FRESHDESK_DOMAIN="other")       # another domain is tried with the saved key
    assert tried[2:] == [("other", KEY)] and main.settings.domain == "other"
    monkeypatch.setattr(main, "check_key", lambda *a: tried.append(a) or answer)
    r = client.put("/api/settings", json={"FRESHDESK_DOMAIN": "third"})
    assert r.json()["detail"]["code"] == error and tried[3:] == [("third", KEY)]
    assert (main.settings.domain, main.settings.api_key) == ("other", KEY)      # refused: the previous ones stay


@pytest.mark.parametrize("refused, answer, expected", [
    (None, None, 200), ("/tickets", 401, 401), ("/tickets", 403, 403), ("/tickets/5/conversations", 403, 403), ("/search/tickets", 403, 403),
    ("/tickets", {"not": "a list"}, 502), ("/tickets", [], 200),
    ("/agents/me", {"ticket_scope": 1}, 200), ("/agents/me", {"ticket_scope": 2}, freshdesk.PARTIAL), ("/agents/me", {"ticket_scope": 3}, freshdesk.PARTIAL),
    ("/agents/me", 403, 200)])      # a key is refused only if Freshdesk says that it does not see every ticket
def test_a_key_must_read_all_that_an_update_needs(monkeypatch, refused, answer, expected):
    asked = []

    def handler(request):
        path = request.url.path.removeprefix("/api/v2")
        asked.append(path)
        if path == refused:
            return httpx.Response(answer, json={}) if isinstance(answer, int) else httpx.Response(200, json=answer)
        return httpx.Response(200, json=[{"id": 5}] if path == "/tickets" else {})
    monkeypatch.setattr(freshdesk, "make_http_client", lambda domain, key: make_http_client(domain, key, httpx.MockTransport(handler)))
    assert freshdesk.check_key("mycompany", KEY) == expected
    if expected == 200:
        assert asked == ["/tickets"] + ["/tickets/5/conversations"] * (answer != []) + ["/search/tickets", "/agents/me"]
    else:
        assert asked[-1] == refused     # the first refusal is enough


def test_check_reads_the_agents_and_saves_nothing(client, settings, monkeypatch):
    tried = []
    monkeypatch.setattr(main, "check_key", lambda *a: tried.append(a) or (200 if a[1] == KEY else 401))
    monkeypatch.setattr(FreshdeskClient, "list_agents", lambda self: [{"id": 1, "contact": {"name": "Anna"}}])
    before, saved = main.settings, client.get("/api/settings").json()
    check = lambda key: client.post("/api/agents/refresh", json={"FRESHDESK_DOMAIN": "https://mycompany.freshdesk.com", "FRESHDESK_API_KEY": key})
    assert check("wrong").json()["detail"]["code"] == "key_rejected"
    assert check(KEY).json() == {"agents": [{"id": 1, "name": "Anna"}], "error": None}
    assert tried == [("mycompany", "wrong"), ("mycompany", KEY)]
    assert main.settings is before and client.get("/api/settings").json() == saved and client.get("/api/agents").json() == []
    assert not settings.db_path.with_name("t.db.key").exists()


def test_agents_are_read_again_on_request(client, monkeypatch):
    refresh = lambda: client.post("/api/agents/refresh", json={})
    assert refresh().json()["detail"]["code"] == "not_configured"
    put(client, FRESHDESK_DOMAIN="mycompany", FRESHDESK_API_KEY=KEY)
    monkeypatch.setattr(FreshdeskClient, "list_agents", lambda self: [{"id": 1, "contact": {"name": "Anna"}}])
    assert refresh().json() == {"agents": [{"id": 1, "name": "Anna"}], "error": None}
    assert [a["name"] for a in client.get("/api/agents").json()] == ["Anna"]
    for error, code in ((FreshdeskError("no", 401), "key_rejected"), (httpx.ConnectError("no"), "freshdesk_unavailable"),
                        (QuotaPaused(datetime.now(timezone.utc)), "quota_paused")):
        def fail(self):
            raise error
        monkeypatch.setattr(FreshdeskClient, "list_agents", fail)
        assert refresh().json()["detail"]["code"] == code


def test_bots_are_excluded_at_once_and_agents_read_again(client, settings):
    with main._conn() as conn:
        db.upsert_agents(conn, [{"id": 1, "contact": {"name": "Anna"}}, {"id": 2, "contact": {"name": "Robot"}}])
        db.set_state(conn, "agents_synced_at", db._now())
        put(client, BOT_AGENT_IDS=[2, 99])
        assert [a["name"] for a in client.get("/api/agents").json()] == ["Anna"]
        assert db.get_state(conn, "agents_synced_at")
        put(client, AGENT_SEARCH_TERMS="smith, jones")
        assert main.settings.agent_search_terms == ["smith", "jones"] and not db.get_state(conn, "agents_synced_at")
    # the bot can be chosen too, and one never seen stays in the list
    assert client.get("/api/settings").json()["agents"] == [
        {"id": 99, "name": "Agent 99"}, {"id": 1, "name": "Anna"}, {"id": 2, "name": "Robot"}]
