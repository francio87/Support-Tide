"""Access to the dashboard: passwords, sessions, 2FA and the limit on attempts."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import logging
import os
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Request, Response

from . import db, secret
from .errors import ApiError
from .freshdesk import iso_utc

log = logging.getLogger("app")

SESSION = timedelta(hours=12)       # then sign in again. It does not expire when idle: the page refreshes by itself
KNOWN_BROWSER = timedelta(days=90)  # how long we remember that a user has signed in from a browser
MAX_FAILURES, WINDOW = 20, 15 * 60  # wrong attempts, seconds
MAX_WIDE_FAILURES = 100             # of all the /64 networks of the same IPv6 /48 together
MAX_CODE_FAILURES, MAX_DAILY_CODE_FAILURES, DAY = 10, 30, 24 * 3600
MIN_PASSWORD, MAX_PASSWORD = 15, 128
FIRST_ADMIN = "admin"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
LOCAL_COOKIE = "support-tide"

# --- passwords ------------------------------------------------------------------
_COST = 2**15, 8, 3  # scrypt N, r, p: 32 MB and about 0.2 seconds. Saved with the hash: they can be raised later
# Many sign-ins at once must not use up memory or threads. Known browsers have their own place: a flood of attempts
# from many addresses fills the other one, and those who have already signed in from theirs still get in.
_hashing = {known: threading.BoundedSemaphore(2) for known in (True, False)}
_queue = {True: threading.BoundedSemaphore(20), False: threading.BoundedSemaphore(15)}  # with those being checked: each one holds a thread, out of 40


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, known: bool) -> bytes:
    busy = ApiError(503, "too_many_logins", "Too many sign-ins at once: try again in a few seconds")
    if not _queue[known].acquire(blocking=False):
        raise busy
    try:
        if not _hashing[known].acquire(timeout=8):
            raise busy
        try:
            # the same accented letter can arrive in two different forms, depending on the computer
            return hashlib.scrypt(unicodedata.normalize("NFKC", password).encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r)
        finally:
            _hashing[known].release()
    finally:
        _queue[known].release()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return ":".join([*map(str, _COST), salt.hex(), _scrypt(password, salt, *_COST, known=True).hex()])


_NOBODY = ":".join([*map(str, _COST), "00" * 16, "00" * 64])  # unknown name: same response time


def _matches(password: str, stored: str, known: bool = False) -> bool:
    n, r, p, salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p), known), bytes.fromhex(digest))


def password_problem(name: str, password: str, symbol: bool = True) -> ApiError | None:
    """Why the password is not accepted. The symbol is required only in those chosen by a person, not in ADMIN_PASSWORD."""
    if len(password) < MIN_PASSWORD:
        return ApiError(422, "password_too_short", f"The password must have at least {MIN_PASSWORD} characters", min=MIN_PASSWORD)
    if len(password) > MAX_PASSWORD:
        return ApiError(422, "password_too_long", f"The password can have at most {MAX_PASSWORD} characters", max=MAX_PASSWORD)
    if any(c.isspace() for c in password):
        return ApiError(422, "password_spaces", "The password cannot contain spaces: use a hyphen to separate words")
    text = password.casefold()
    named = any(len(part) > 3 and part in text for part in name.casefold().split())  # even just the surname
    if named or "supporttide" in "".join(filter(str.isalnum, text)) or len(set(text)) < 5:
        return ApiError(422, "password_too_easy",
                        "Password too easy: do not use the user name, the name of the app or a few repeated characters")
    if symbol and not any(unicodedata.category(c)[0] in "PS" for c in password):  # punctuation and symbols
        return ApiError(422, "password_no_symbol", "The password must contain at least one symbol, e.g. ! - @ #")
    return None


def prepare_first_admin(conn: sqlite3.Connection) -> None:
    """At startup: until an administrator has chosen their own password, `admin` gets a temporary one, from ADMIN_PASSWORD
    or a new random one. This way a password never used does not stay valid in the logs of an earlier start."""
    if db.first_admin(conn):
        return
    chosen = os.getenv("ADMIN_PASSWORD", "").strip()
    if chosen and (problem := password_problem(FIRST_ADMIN, chosen, symbol=False)):
        raise ValueError(f"ADMIN_PASSWORD is not valid. {problem.message}")
    password = chosen or secrets.token_hex(16)  # 32 characters, like openssl rand -hex 16
    hashed = hash_password(password)
    with db.transaction(conn):
        if db.first_admin(conn):    # created from the terminal just now
            return
        if user := db.find_user(conn, FIRST_ADMIN):
            db.set_password(conn, user["id"], hashed, must_change=True)
            db.set_admin(conn, user["id"], True)
        else:
            db.create_user(conn, FIRST_ADMIN, hashed, admin=True, must_change=True)
    if chosen:
        log.warning("First sign-in: enter as %s with the password in ADMIN_PASSWORD, then change it", FIRST_ADMIN)
        return
    line = "═" * 68
    # print and not log: the password must not end up in support-tide.log
    print(f"""
  {line}
   FIRST SIGN-IN

   User:      {FIRST_ADMIN}
   Password:  {password}

   Temporary password: it works until the next restart, then a new
   one is generated. To keep one of your own, sign in and change it.
  {line}
""", file=sys.stderr, flush=True)


# --- attempts -------------------------------------------------------------------
# The limit is on whoever tries, never on the name: anyone who knows a user name could lock that person out.
_failures: dict[tuple[str, int], list[float]] = {}  # (who, window in seconds). In memory: there is only one process
_failures_lock = threading.Lock()


def _address(request: Request) -> str:
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback:  # from this computer all of 127.0.0.0/8 can be used
        return "127.0.0.1"
    # whoever has IPv6 usually has a whole /64 network
    return str(ipaddress.ip_network((ip, 64), strict=False) if ip.version == 6 else ip)


def who_tries(conn: sqlite3.Connection, request: Request, user: sqlite3.Row | None) -> str:
    """Who pays for wrong attempts: the browser, if `user` has signed in from it before, otherwise the address."""
    token = _token(request)
    # it searches even if `user` does not exist, or the time taken would tell which names do
    known = db.session_user(conn, _digest(token), expired=True) if token else None
    return f"browser {_digest(token)[:12]}" if token and known and user and known["id"] == user["id"] else f"address {_address(request)}"


def check_password(who: str, password: str, stored: str | None) -> bool:
    """`stored` None = the user does not exist."""
    def check() -> bool:
        return _attempt(who, MAX_FAILURES, lambda: _matches(password, stored or _NOBODY, who.startswith("browser")))
    if not who.endswith("/64"):
        return check()
    # whoever has a /48 has 65,536 /64 networks: together they get a limit too, higher because more people can be in there
    return _attempt(f"network {ipaddress.ip_network(who.split()[1]).supernet(new_prefix=48)}", MAX_WIDE_FAILURES, check)


def _attempt(who: str, limit: int, check: Callable[[], bool], window: int = WINDOW) -> bool:
    """The attempt is counted before it is checked, so parallel requests cannot get around the limit, and a success
    does not clear the earlier failures."""
    key, now = (who, window), time.monotonic()
    with _failures_lock:
        for old in [k for k, times in _failures.items() if times[-1] <= now - k[1]]:
            del _failures[old]
        times = [t for t in _failures.get(key, []) if t > now - window]
        if len(times) >= limit:
            if window >= DAY:
                raise ApiError(429, "too_many_attempts_today", "Too many wrong attempts: try again later, in 24 hours at most")
            minutes = window // 60
            raise ApiError(429, "too_many_attempts", f"Too many wrong attempts: try again later, in {minutes} minutes at most", minutes=minutes)
        _failures[key] = [*times, now]
    wrong = False
    try:
        wrong = not check()
    finally:
        if not wrong:
            with _failures_lock:
                left = _failures.get(key, [])
                if now in left:
                    left.remove(now)
                if not left:
                    _failures.pop(key, None)
    return not wrong


# --- sessions -------------------------------------------------------------------
def is_local(request: Request) -> bool:
    return request.url.hostname in LOCAL_HOSTS


def _cookie(request: Request) -> str:
    # with __Host- the browser accepts the cookie only over HTTPS and from this site, not from another one on the same domain
    return LOCAL_COOKIE if is_local(request) else f"__Host-{LOCAL_COOKIE}"


def _token(request: Request) -> str | None:
    return request.cookies.get(_cookie(request))


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn: sqlite3.Connection, user_id: int, duration: timedelta = SESSION) -> str:
    token, now = secrets.token_urlsafe(32), datetime.now(timezone.utc)
    db.add_session(conn, _digest(token), user_id, iso_utc(now + duration), iso_utc(now - KNOWN_BROWSER))
    return token


def end_session(conn: sqlite3.Connection, token: str) -> None:
    db.delete_session(conn, _digest(token))


def enter(conn: sqlite3.Connection, request: Request, response: Response, user_id: int) -> None:
    """Opens a new session in this browser, in place of the one that was there."""
    with db.transaction(conn):
        if old := _token(request):
            end_session(conn, old)
        token = new_session(conn, user_id)
        db.mark_login(conn, user_id)
    response.set_cookie(_cookie(request), token, max_age=int(KNOWN_BROWSER.total_seconds()),
                        path="/", secure=not is_local(request), httponly=True, samesite="strict")


def leave(conn: sqlite3.Connection, request: Request) -> None:
    # the cookie stays: it no longer gives access, but it says that the user has signed in from this browser before
    if token := _token(request):
        db.expire_session(conn, _digest(token))


def current_user(conn: sqlite3.Connection, request: Request) -> sqlite3.Row | None:
    token = _token(request)
    return db.session_user(conn, _digest(token)) if token else None


# --- 2FA: time-based codes (TOTP, RFC 6238) and recovery codes --------------------
STEP = 30  # seconds
_key_lock = threading.Lock()


def totp_code(key: bytes, step: int, digits: int = 6) -> str:
    h = hmac.digest(key, step.to_bytes(8), "sha1")
    start = h[-1] & 15
    return str((int.from_bytes(h[start:start + 4]) & 0x7FFFFFFF) % 10**digits).zfill(digits)


def _totp_key(db_path: Path, seed: str, create: bool = False) -> bytes | None:
    """The user's key, derived from `seed` and from the secret in `totp.key`: next to the database but outside it, so a
    copy of the database alone is not enough to compute the codes."""
    path = db_path.with_name("totp.key")
    with _key_lock:
        if create and not path.exists():
            secret.write_new(path, secrets.token_bytes(32)).replace(path)
    try:
        return hmac.digest(path.read_bytes(), seed.encode(), "sha256")[:20]
    except FileNotFoundError:
        log.warning("%s is missing: 2FA codes cannot be checked. Recovery codes still work, or an administrator can remove 2FA", path)
        return None


def start_totp(conn: sqlite3.Connection, db_path: Path, user: sqlite3.Row) -> dict:
    """New key, to be confirmed with a code: until then 2FA is not on."""
    seed = secrets.token_hex(16)
    key = base64.b32encode(_totp_key(db_path, seed, create=True)).decode()  # pyright: ignore[reportArgumentType]: just created, it is there
    db.start_totp(conn, user["id"], seed)
    return {"secret": key, "uri": f"otpauth://totp/Support%20Tide:{quote(user['name'], safe='')}?secret={key}&issuer=Support%20Tide"}


def _matching_step(conn: sqlite3.Connection, db_path: Path, user_id: int, code: str) -> int | None:
    totp = db.get_totp(conn, user_id)
    key = _totp_key(db_path, totp["seed"]) if totp else None
    now = int(time.time()) // STEP
    # also the previous code and the next one: the phone's clock can be a little slow or fast
    return next((s for s in (now, now - 1, now + 1) if key and hmac.compare_digest(totp_code(key, s), code)), None)


def _attempt_code(who: str, check: Callable[[], bool]) -> bool:
    """Also a daily limit: with the short limit alone, whoever has the password would guess a code within a few months."""
    who = f"code {who}"
    return _attempt(who, MAX_DAILY_CODE_FAILURES, lambda: _attempt(who, MAX_CODE_FAILURES, check), DAY)


def _clean(code: str) -> str:
    return "".join(c for c in code.upper() if c.isascii() and c.isalnum())


def confirm_totp(conn: sqlite3.Connection, db_path: Path, user_id: int, code: str) -> list[str] | None:
    """Turns 2FA on and returns the recovery codes: the database keeps only their hash. None = wrong code."""
    codes = [base64.b32encode(secrets.token_bytes(10)).decode() for _ in range(10)]

    def check() -> bool:
        step = _matching_step(conn, db_path, user_id, _clean(code))
        return step is not None and db.confirm_totp(conn, user_id, step, [_digest(c) for c in codes])
    if not _attempt_code(str(user_id), check):
        return None
    return ["-".join(c[i:i + 4] for i in range(0, 16, 4)) for c in codes]


def check_code(conn: sqlite3.Connection, db_path: Path, who: str, user_id: int, code: str) -> bool:
    """Code from the app or recovery code: each works only once. From new browsers the limit is per user: here it cannot be
    used to lock others out, because only someone who already has the right password gets this far."""
    code = _clean(code)

    def check() -> bool:
        if len(code) != 6:
            return db.use_recovery_code(conn, user_id, _digest(code))
        step = _matching_step(conn, db_path, user_id, code)
        return step is not None and db.use_totp_step(conn, user_id, step)
    # not a counter for each browser: whoever changes the password gets a new cookie, and with it a new counter
    return _attempt_code(f"known {user_id}" if who.startswith("browser") else str(user_id), check)
