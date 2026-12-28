"""Access: who gets in, what they can do and who pays for wrong attempts."""
import base64
import re
import sys
import threading

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import auth, db, main
from app.sync import KEY_CANNOT_READ, KEY_SEES_PART
from scripts import admin
from .conftest import logged_in

SITE = "https://dash.example.it"
GOOD, NEW = "correcthorsebatterystaple", "three-owls-in-a-café"  # GOOD has no symbols
DEL = {"x-requested-with": "support-tide"}


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch):
    cheap = 16, 8, 1  # the real one is slow on purpose
    monkeypatch.setattr(auth, "_COST", cheap)
    monkeypatch.setattr(auth, "_NOBODY", ":".join([*map(str, cheap), "00" * 16, "00" * 64]))


@pytest.fixture()
def mario(settings):
    with main._conn() as conn:
        return db.create_user(conn, "mario", auth.hash_password(GOOD), admin=False, must_change=False)["id"]


def browser(address="203.0.113.7", site=SITE):
    return TestClient(main.app, base_url=site, client=(address, 50000))


def login(who, password=GOOD, name="mario", **kw):
    return who.post("/api/login", json={"name": name, "password": password}, **kw).status_code


def routes():
    return [(m, r.path.replace("{group_id}", "1").replace("{user_id}", "1").replace("{day}", "2026-12-19"))
            for r in main.app.routes if isinstance(r, APIRoute) for m in r.methods]


def test_everything_is_closed_without_a_session(settings):
    assert len(routes()) > 20
    for method, path in routes():
        if path not in ("/api/login", "/api/health"):
            assert browser().request(method, path).status_code == 401, (method, path)
    for path in ("/openapi.json", "/docs"):
        assert browser().get(path).status_code == 404


def test_health_is_open_and_requests_never_reach_the_database(settings, monkeypatch):
    def health():
        r = browser().get("/api/health")
        return r.status_code, r.json()

    main._check_database()
    settings.db_path.write_bytes(b"not a database" * 100)
    assert health() == (200, {"status": "ok"})      # still the last check: this request did not read
    main._check_database()                          # it fails, so the last good one gets old
    monkeypatch.setattr(main, "_db_read_at", main._db_read_at - 3 * main.HEALTH_SECONDS)
    assert health()[0] == 503


def test_users_can_read_but_only_admins_can_write(client):
    reader = logged_in("Reader", admin=False)
    own = {"/api/login", "/api/logout", "/api/me/password", "/api/me/language", "/api/me/totp", "/api/me/totp/disable"}
    for method, path in routes():
        if path not in own and (method != "GET" or path.startswith(("/api/users", "/api/settings"))):
            assert reader.request(method, path, json={}, headers=DEL).status_code == 403, (method, path)
    for path in ("status", "agents", "groups", "waiting", "work", "calendar", "export.csv", "me"):
        r = reader.get(f"/api/{path}")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", path
    for saved, shown in ("ConnectError: 10.0.0.5", ""), ("PermissionError: Freshdesk 401: invalid", "Freshdesk 401"), (f"FreshdeskError: {KEY_CANNOT_READ}: x", KEY_CANNOT_READ), \
            (f"FreshdeskError: {KEY_SEES_PART}: x", KEY_SEES_PART), (None, None):
        with main._conn() as conn:
            db.set_state(conn, "last_error", saved)
            db.set_state(conn, "agents_error", saved)
        read, full = reader.get("/api/status").json(), client.get("/api/status").json()
        assert (read["last_error"], read["agents_error"], full["last_error"], full["agents_error"]) == (shown, None, saved, saved)
    for language in ("en", "it"):
        assert reader.put("/api/me/language", json={"language": language}).status_code == 204
        assert reader.get("/api/me").json()["language"] == language and client.get("/api/me").json()["language"] is None
    assert reader.put("/api/me/language", json={"language": "Italian"}).status_code == 422


def test_login_cookie_logout_and_expiry(mario, settings):
    pc = browser()
    assert pc.get("/api/me").status_code == 401
    r = pc.post("/api/login", json={"name": " MARIO ", "password": GOOD})
    assert r.status_code == 200 and r.json()["name"] == "mario" and "password" not in r.json()
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith("__host-") and all(x in cookie for x in ("; secure", "; httponly", "; samesite=strict", "; path=/"))
    assert pc.get("/api/me").json()["admin"] is False
    token = pc.cookies["__Host-support-tide"]
    assert pc.post("/api/logout", json={}).status_code == 204
    assert pc.cookies["__Host-support-tide"] == token and pc.get("/api/me").status_code == 401   # the cookie no longer lets anyone in
    login(pc)
    with main._conn() as conn:
        assert pc.cookies["__Host-support-tide"] != token
        conn.execute("UPDATE sessions SET expires_at = '2026-01-01T00:00:00Z'")
        conn.commit()
    assert pc.get("/api/me").status_code == 401


def test_password_never_travels_in_clear(mario):
    r = browser(site="http://dash.example.it").post("/api/login", json={"name": "mario", "password": GOOD},
                                                    headers={"origin": "http://dash.example.it"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "https_required"
    here = browser(site="http://127.0.0.1:8000")            # on one's own computer HTTPS is not needed
    assert login(here, headers={"origin": "http://127.0.0.1:8000"}) == 200 and here.get("/api/me").status_code == 200
    assert login(browser(), headers={"origin": "https://evil.example"}) == 403


def test_knowing_a_name_is_not_enough_to_lock_that_person_out(mario):
    office = "203.0.113.7"
    own_browser = browser(office)
    assert login(own_browser) == 200
    own_browser.post("/api/logout", json={})
    other_user = browser(office)
    logged_in("anna", admin=False)
    with main._conn() as conn:
        anna = db.find_user(conn, "anna")["id"]
        other_user.cookies.set("__Host-support-tide", auth.new_session(conn, anna))
    # the attack: someone who knows the name gets the password wrong, even with a valid session of another user
    assert [login(other_user, "wrong") for _ in range(auth.MAX_FAILURES)] == [401] * auth.MAX_FAILURES
    assert login(other_user) == login(browser(office)) == 429           # they locked themselves out
    assert login(browser(office), name="nobody") == 429                # and do not find out which names exist
    assert login(own_browser) == 200                                    # Mario gets in from his browser, even from there...
    assert login(browser("198.51.100.4")) == 200                        # ...and from anywhere else
    # the counter of his browser is his alone, and not even he can try forever
    assert {login(own_browser, "wrong") for _ in range(auth.MAX_FAILURES)} == {401}
    assert login(own_browser) == 429 and login(browser("198.51.100.4")) == 200


def test_failures_expire_and_success_does_not_clear_them(mario, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    for _ in range(auth.MAX_FAILURES - 1):
        assert login(browser(), "wrong") == 401
    assert login(browser()) == login(browser()) == 200      # a successful sign-in does not count, but does not reset
    assert login(browser(), "wrong") == 401 and login(browser()) == 429
    now[0] += auth.WINDOW + 1
    assert login(browser()) == 200
    assert not auth._failures


@pytest.mark.parametrize("a, b, same", [
    ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True), ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
    ("::ffff:203.0.113.7", "203.0.113.7", True), ("::ffff:203.0.113.7", "::ffff:203.0.113.8", False),
    ("127.0.0.1", "127.0.0.2", True)])
def test_which_addresses_share_the_limit(mario, a, b, same):
    for _ in range(auth.MAX_FAILURES):
        login(browser(a), "wrong")
    assert login(browser(b)) == (429 if same else 200)


def test_a_whole_ipv6_network_has_its_own_limit(mario):
    for i in range(auth.MAX_WIDE_FAILURES):     # one attempt from each /64
        assert login(browser(f"2001:db8:1:{i:x}::1"), "wrong") == 401
    assert login(browser("2001:db8:1:ffff::1")) == 429 and login(browser("2001:db8:2::1")) == 200


def test_a_flood_of_attempts_does_not_keep_out_known_browsers(mario, monkeypatch):
    pc = browser()
    login(pc)
    monkeypatch.setitem(auth._queue, False, threading.BoundedSemaphore(1))
    with auth._queue[False]:
        assert login(browser()) == 503 and login(pc) == 200


def test_new_user_must_choose_a_password(client):
    r = client.post("/api/users", json={"name": "Lucia", "admin": False})
    assert r.status_code == 201 and len(r.json()["password"]) >= auth.MIN_PASSWORD
    temporary = r.json()["password"]
    assert client.post("/api/users", json={"name": "lucia"}).status_code == 409
    assert all("password" not in u for u in client.get("/api/users").json())
    pc, phone = browser(), browser()
    assert login(pc, temporary, "Lucia") == login(phone, temporary, "Lucia") == 200
    assert pc.get("/api/me").json()["must_change"] and pc.get("/api/waiting").status_code == 403

    def change(new, current=temporary):
        return pc.put("/api/me/password", json={"current": current, "new": new}).status_code
    for bad in ("short!", "a!" * 10, "lucia-lucia-lucia", "SupportTide-2026", "Support-Tide-2026", "three owls in a café!", GOOD):
        assert change(bad) == 422, bad
    assert auth.password_problem("Lucia Bianchi", "bianchi-2026-summer")
    assert change(NEW, "wrong") == 403
    assert change(NEW) == 200 and change(NEW, NEW) == 422
    assert pc.get("/api/waiting").status_code == 200 and phone.get("/api/me").status_code == 401    # whoever was signed in elsewhere is out
    # and it no longer counts as a known browser: whoever knew the old password cannot try the new one without limit
    assert {login(phone, temporary, "Lucia") for _ in range(auth.MAX_FAILURES)} == {401}
    assert login(browser(), NEW, "Lucia") == 429 and login(pc, NEW, "Lucia") == 200


def test_totp_matches_the_rfc():
    # RFC 6238, appendix B, SHA1
    for t, code in ((59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (20000000000, "65353130")):
        assert auth.totp_code(b"12345678901234567890", t // 30, 8) == code


@pytest.fixture()
def phone(monkeypatch):
    """The app on the phone: gives the current code, or the one `steps` steps later. tick() lets 30 seconds pass."""
    class Phone:
        now, key = 1_800_000_000, b""

        def code(self, steps=0):
            return auth.totp_code(self.key, self.now // auth.STEP + steps)

        def tick(self, steps=1):
            self.now += steps * auth.STEP
    p = Phone()
    monkeypatch.setattr(auth.time, "time", lambda: p.now)
    return p


def activate(pc, phone, password=GOOD):
    r = pc.post("/api/me/totp", json={"password": password})
    assert r.status_code == 200 and f"secret={r.json()['secret']}" in r.json()["uri"]
    phone.key = base64.b32decode(r.json()["secret"])
    codes = pc.put("/api/me/totp", json={"code": phone.code()}).json()["recovery_codes"]
    phone.tick()
    return codes


def enter(who, code=None, password=GOOD):
    r = who.post("/api/login", json={"name": "mario", "password": password, "code": code})
    who.left = r.json().get("recovery_codes")
    return "code needed" if r.json().get("code_required") else r.status_code


def test_second_factor_is_optional_and_each_code_works_once(mario, phone, settings):
    pc, other = browser(), browser()
    login(pc)
    login(other)
    assert pc.post("/api/me/totp", json={"password": "wrong"}).status_code == 403
    phone.key = base64.b32decode(pc.post("/api/me/totp", json={"password": GOOD}).json()["secret"])
    assert pc.put("/api/me/totp", json={"code": phone.code(5)}).status_code == 422
    assert enter(browser()) == 200                          # not on until confirmed: a badly scanned QR code does not lock anyone out
    codes = activate(pc, phone)
    assert len(set(codes)) == 10 and pc.get("/api/me").json()["totp"] is True
    assert other.get("/api/me").status_code == 401          # whoever signed in with the password alone is out
    assert pc.post("/api/me/totp", json={"password": GOOD}).status_code == 409

    new = browser()
    assert enter(new) == "code needed" and new.get("/api/me").status_code == 401
    assert enter(new, "000000", password="wrong") == 401
    code = phone.code()
    assert enter(new, f" {code[:3]} {code[3:]} ") == 200 and enter(browser(), code) == 401      # already used
    assert enter(browser(), phone.code(1)) == 200           # the phone is a few seconds fast
    assert enter(browser(), phone.code()) == 401            # older than the last one used
    phone.tick(3)
    assert enter(browser(), phone.code(-2)) == enter(browser(), phone.code(2)) == 401
    assert enter(new, codes[0].lower()) == 200 and new.left == 9 and enter(browser(), codes[0]) == 401
    assert pc.get("/api/me").json()["recovery_codes"] == 9

    def disable(password, code):
        return pc.post("/api/me/totp/disable", json={"password": password, "code": code}).status_code
    assert disable("wrong", codes[1]) == disable(GOOD, "123") == 403
    assert disable(GOOD, codes[1]) == 204 and enter(browser()) == 200
    assert pc.get("/api/me").json()["recovery_codes"] == 0


def test_wrong_codes_are_limited_but_only_after_the_right_password(mario, phone, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])
    pc, before = browser(), browser()
    login(pc)
    login(before)
    codes = activate(pc, phone)
    for _ in range(30):
        enter(browser("198.51.100.4"), "000000", password="wrong")      # does not get to the code: uses up no attempt
    assert {enter(browser(f"203.0.113.{i}"), "abc") for i in range(auth.MAX_CODE_FAILURES)} == {401}
    assert enter(browser("203.0.113.99"), phone.code()) == 429              # from all addresses together
    assert enter(before, phone.code()) == 429                               # signed in when the password was enough: does not count
    assert enter(pc, phone.code()) == 200                                   # his browser has its own counter
    for _ in range(2):                                                      # two more rounds of 10: that makes 30 in a day
        clock[0] += auth.WINDOW + 1
        assert {enter(browser(), "abc") for _ in range(auth.MAX_CODE_FAILURES)} == {401}
    clock[0] += auth.WINDOW + 1
    phone.tick()
    assert enter(browser(), phone.code()) == 429 and enter(pc, phone.code()) == 200
    clock[0] += auth.DAY
    phone.tick()
    assert enter(browser(), phone.code()) == 200
    # changing password gives the browser a new cookie, not new attempts
    assert {enter(pc, "abc") for _ in range(auth.MAX_CODE_FAILURES)} == {401}
    assert pc.put("/api/me/password", json={"current": GOOD, "new": NEW}).status_code == 200
    phone.tick()
    assert enter(pc, phone.code(), password=NEW) == 429
    clock[0] += auth.WINDOW + 1
    assert {enter(browser(), "abc", password=NEW) for _ in range(auth.MAX_CODE_FAILURES)} == {401}
    with main._conn() as conn:
        dump = "\n".join(conn.iterdump())
    assert base64.b32encode(phone.key).decode() not in dump and phone.key.hex() not in dump
    assert not any(c in dump or c.replace("-", "") in dump for c in codes)
    assert pc.post("/api/me/totp/disable", json={"password": NEW, "code": codes[0]}).status_code == 204
    pc.post("/api/me/totp", json={"password": NEW})
    assert pc.put("/api/me/totp", json={"code": "000000"}).status_code == 429       # the confirmation is limited too


def test_lost_phone(client, mario, phone, settings, monkeypatch):
    pc = browser()
    login(pc)
    codes = activate(pc, phone)
    secret = settings.db_path.with_name("totp.key")
    assert secret.stat().st_mode & 0o777 == 0o600
    kept = secret.read_bytes()
    secret.unlink()                                         # only the database was copied: the app's codes are not enough
    assert enter(browser(), phone.code()) == 401 and enter(browser(), codes[0]) == 200
    secret.write_bytes(kept)
    assert client.get("/api/users").json()[1]["totp"] is True
    assert client.delete(f"/api/users/{mario}/totp", headers=DEL).status_code == 204
    assert enter(browser()) == 200                          # the password stays the same
    activate(pc, phone)
    monkeypatch.setattr(admin, "get_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["admin", "mario"])
    monkeypatch.setattr(admin, "getpass", lambda _: NEW)
    assert admin.main() == 0 and enter(browser(), password=NEW) == 200


def test_what_changes_during_the_password_check_wins(client, mario, phone, monkeypatch):
    real = auth._matches

    def during_the_check(action):
        def matches(*args):
            monkeypatch.setattr(auth, "_matches", real)
            action()
            return real(*args)
        monkeypatch.setattr(auth, "_matches", matches)
    thief, owner, temporary = browser(), browser(), []
    login(thief)
    during_the_check(lambda: temporary.append(client.post(f"/api/users/{mario}/password", json={}).json()["password"]))
    assert thief.put("/api/me/password", json={"current": GOOD, "new": NEW}).status_code == 409
    assert thief.get("/api/me").status_code == 401 and login(owner, *temporary) == 200      # the reset wins
    during_the_check(lambda: owner.put("/api/me/password", json={"current": temporary[0], "new": NEW}))
    assert login(thief, *temporary) == 401 and thief.get("/api/me").status_code == 401
    pc = browser()
    login(pc, NEW)
    during_the_check(lambda: activate(owner, phone, NEW))
    assert pc.put("/api/me/password", json={"current": NEW, "new": GOOD + "!"}).status_code == 409     # it would have stayed in without the code
    assert owner.post("/api/me/totp/disable", json={"password": NEW, "code": phone.code(1)}).status_code == 204
    during_the_check(lambda: activate(owner, phone, NEW))
    assert login(thief, NEW) == 401 and thief.get("/api/me").status_code == 401             # it would have skipped the code
    assert owner.get("/api/me").json()["totp"] is True


def test_admin_manages_the_others_but_not_himself(client, mario):
    pc = browser()
    login(pc)
    assert client.put(f"/api/users/{mario}", json={"admin": True}).json()["admin"] is True
    assert pc.get("/api/users").status_code == 200          # takes effect at once, without signing in again
    new = client.post(f"/api/users/{mario}/password", json={}).json()["password"]
    assert pc.get("/api/me").status_code == 401 and login(pc) == 401 and login(pc, new) == 200
    me = client.get("/api/me").json()["id"]
    for r in (client.put(f"/api/users/{me}", json={"admin": False}), client.delete(f"/api/users/{me}", headers=DEL),
              client.post(f"/api/users/{me}/password", json={}), client.delete(f"/api/users/{me}/totp", headers=DEL)):
        assert r.status_code == 409
    pc.put("/api/me/language", json={"language": "it"})
    assert client.delete(f"/api/users/{mario}", headers=DEL).status_code == 204
    with main._conn() as conn:
        assert not conn.execute("SELECT * FROM user_language").fetchall()
    assert pc.get("/api/me").status_code == 401 and login(pc, new) == 401
    assert client.delete(f"/api/users/{mario}", headers=DEL).status_code == 404


def test_two_administrators_cannot_remove_each_other(client, mario, monkeypatch):
    client.put(f"/api/users/{mario}", json={"admin": True})
    other, boss, real = browser(), client.get("/api/me").json()["id"], db.transaction
    login(other)

    def meanwhile(conn):    # the request of `other` has been let in, but the one of `client` is faster
        monkeypatch.setattr(db, "transaction", real)
        assert client.put(f"/api/users/{mario}", json={"admin": False}).status_code == 200
        return real(conn)
    monkeypatch.setattr(db, "transaction", meanwhile)
    assert other.put(f"/api/users/{boss}", json={"admin": False}).status_code == 403
    assert client.get("/api/users").status_code == 200


def test_nothing_secret_is_readable(mario, settings, caplog):
    pc = browser()
    login(pc)
    login(pc, "I will tell nobody")
    login(pc, "x", name="password in the wrong field")
    with main._conn() as conn:
        dump = "\n".join(conn.iterdump())
    for secret in (GOOD, pc.cookies["__Host-support-tide"]):
        assert secret not in dump
    assert "Sign-in refused: mario" in caplog.text and "unknown name" in caplog.text
    assert "wrong field" not in caplog.text and "tell nobody" not in caplog.text


def test_first_admin_is_prepared_at_startup(settings, monkeypatch, capsys, caplog):
    def start(chosen=""):
        """One startup: returns the password shown in the console."""
        monkeypatch.setenv("ADMIN_PASSWORD", chosen)
        with TestClient(main.app):
            shown = re.search(r"Password: +(\S+)", capsys.readouterr().err)
        return shown and shown[1]

    first, second = start(), start()
    pc = browser()
    assert first != second and login(pc, first, "admin") == 401      # a new one at every restart
    assert len(second) == 32
    assert login(pc, second, "admin") == 200 and pc.get("/api/me").json()["must_change"]
    assert browser().post("/api/login", json={"name": "Boss", "password": GOOD}).json()["detail"]["code"] == "wrong_first_login"
    for bad in ("short", "correct horse battery staple"):
        with pytest.raises(ValueError, match="ADMIN_PASSWORD"):
            start(bad)
    assert start(GOOD) is None and login(pc, GOOD, "admin") == 200
    assert pc.put("/api/me/password", json={"current": GOOD, "new": NEW}).status_code == 200
    assert start() is None and start("short") is None                # once the password is chosen, the variable no longer counts
    assert login(browser(), GOOD, "admin") == 401 and login(browser(), NEW, "admin") == 200
    assert browser().post("/api/login", json={"name": "Boss", "password": GOOD}).json()["detail"]["code"] == "wrong_login"
    assert not any(p in caplog.text for p in (first, second, GOOD))


def test_first_admin_is_created_from_the_terminal(settings, monkeypatch, capsys):
    with main._conn() as conn:
        auth.prepare_first_admin(conn)
    monkeypatch.setattr(admin, "get_settings", lambda: settings)

    def run(*typed, name="Boss"):
        answers = iter(typed)
        monkeypatch.setattr(sys, "argv", ["admin", name])
        monkeypatch.setattr(admin, "getpass", lambda _: next(answers))
        return admin.main()
    assert run("short!") == run(GOOD, GOOD) == run(NEW, NEW + "!") == 1 and run(name=" ") == 2
    assert run(NEW, NEW) == 0
    pc = browser()
    with main._conn() as conn:
        assert [u["name"] for u in db.list_users(conn)] == ["Boss"]     # the temporary password of admin does not stay valid
    assert login(pc, NEW, "boss") == 200 and pc.get("/api/users").status_code == 200
    assert run(NEW + "!", NEW + "!") == 0                    # forgotten: it is reset, and whoever was signed in is out
    assert pc.get("/api/me").status_code == 401 and login(pc, NEW + "!", "Boss") == 200
