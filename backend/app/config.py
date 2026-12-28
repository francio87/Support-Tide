"""Configuration: what is saved from the Settings page, then the .env in the project folder, then the default values."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field, replace
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from . import db, secret, workdays

PROJECT_DIR = Path(__file__).resolve().parents[2]  # project root: .env and data/ are here
load_dotenv(PROJECT_DIR / ".env")

# .env entries that can also be changed from the page, with their field in Settings. Left out on purpose: DB_PATH, which says
# where the database with these settings is, ALLOWED_HOSTS, which protects the page itself, and ADMIN_PASSWORD, which is only
# for the first sign-in (auth.py).
EDITABLE = {
    "FRESHDESK_DOMAIN": "domain", "FRESHDESK_API_KEY": "api_key", "TIMEZONE": "timezone", "HOLIDAYS": "holidays", "WORKDAYS": "workdays",
    "WORK_HOURS": "work_hours", "SYNC_SECONDS": "sync_seconds",
    "LOG_LEVEL": "log_level", "AGENT_SEARCH_TERMS": "agent_search_terms", "MAX_REQUESTS_PER_MINUTE": "max_requests_per_minute",
    "QUOTA_RESERVE_PERCENT": "quota_reserve_percent", "QUOTA_RESERVE_OFF_HOURS": "quota_reserve_off_hours",
    "TICKET_BASE_URL": "ticket_base_url", "BOT_AGENT_IDS": "bot_agent_ids",
}


@dataclass(frozen=True)
class Settings:
    domain: str
    api_key: str
    timezone: str
    sync_seconds: int
    db_path: Path
    holidays: str = "italy"                 # these three: see parse_... in workdays.py
    workdays: tuple[str, ...] = workdays.WEEKDAYS[:5]
    work_hours: tuple[int, int] = (7, 20)   # for the API quota, when the other integrations are in use, and for the nightly check
    agent_search_terms: list[str] = field(default_factory=list)
    log_level: str = "INFO"
    max_requests_per_minute: int = 120
    quota_reserve_percent: int = 40
    quota_reserve_off_hours: int = 10
    ticket_base_url: str = ""
    bot_agent_ids: list[int] = field(default_factory=list)
    allowed_hosts: list[str] = field(default_factory=list)
    saved: list[str] = field(default_factory=list)  # entries taken from the page and not from the .env

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def configured(self) -> bool:
        return bool(self.domain and self.api_key)


def get_settings(saved: Mapping[str, str] = {}) -> Settings:
    """`saved`: entries saved from the page, written as in the .env; they take precedence even when empty."""
    def _env(name: str, default: str = "") -> str:
        """A line left empty counts as missing."""
        return saved.get(name, os.getenv(name, "")).strip() or default

    db_path = Path(_env("DB_PATH", "data/support-tide.db"))
    if not db_path.is_absolute():
        db_path = PROJECT_DIR / db_path
    domain = _env("FRESHDESK_DOMAIN")
    # also accepts "mycompany.freshdesk.com" or the full URL
    domain = domain.removeprefix("https://").removeprefix("http://").split(".freshdesk.com")[0].strip("/")
    timezone = _env("TIMEZONE", "Europe/Rome")
    ZoneInfo(timezone)  # a wrong time zone must stop the startup, not every request
    ticket_base_url = _env("TICKET_BASE_URL").rstrip("/")
    if ticket_base_url and not ticket_base_url.lower().startswith(("https://", "http://")):
        ticket_base_url = f"https://{ticket_base_url}"  # or the browser would take the links for pages of the dashboard
    return Settings(
        domain=domain,
        api_key=_env("FRESHDESK_API_KEY"),
        timezone=timezone,
        holidays=workdays.parse_holidays(_env("HOLIDAYS", "italy")),
        workdays=workdays.parse_workdays(_env("WORKDAYS", "mon,tue,wed,thu,fri")),
        work_hours=workdays.parse_hours(_env("WORK_HOURS", "7-20")),
        sync_seconds=max(30, int(_env("SYNC_SECONDS", "60"))),
        db_path=db_path,
        agent_search_terms=[t.strip() for t in _env("AGENT_SEARCH_TERMS").split(",") if t.strip()],
        log_level=_env("LOG_LEVEL", "INFO").upper(),
        max_requests_per_minute=max(1, int(_env("MAX_REQUESTS_PER_MINUTE", "120"))),
        # share of the account's hourly quota left to the other integrations, even none. With 100% there would be nothing left for us
        quota_reserve_percent=min(90, max(0, int(_env("QUOTA_RESERVE_PERCENT", "40")))),
        quota_reserve_off_hours=min(90, max(0, int(_env("QUOTA_RESERVE_OFF_HOURS", "10")))),
        ticket_base_url=ticket_base_url or (f"https://{domain}.freshdesk.com" if domain else ""),
        bot_agent_ids=[int(x) for x in _env("BOT_AGENT_IDS").split(",") if x.strip()],
        allowed_hosts=[h.strip() for h in _env("ALLOWED_HOSTS").split(",") if h.strip()],
        saved=sorted(saved),
    )


def read_saved(conn: sqlite3.Connection) -> dict[str, str]:
    """As it is in the database: the API key is encrypted."""
    return json.loads(db.get_state(conn, "settings") or "{}")


def from_saved(saved: Mapping[str, str], db_path: Path) -> Settings:
    plain = dict(saved)
    if token := plain.pop("FRESHDESK_API_KEY", None):
        key = secret.decrypt(db_path, token)
        if key:     # otherwise the one in the .env is used
            plain["FRESHDESK_API_KEY"] = key
    return replace(get_settings(plain), db_path=db_path)


def load_settings() -> Settings:
    """The settings in use, including those saved from the page."""
    db_path = get_settings().db_path
    for path in (db_path.parent, db_path):
        if path.exists() and not os.access(path, os.W_OK):
            sys.exit(f"Cannot write to {path}: it must belong to user {os.getuid()}. With Docker, see APP_UID in docker/.env")
    with closing(db.connect(db_path)) as conn:
        return from_saved(read_saved(conn), db_path)
