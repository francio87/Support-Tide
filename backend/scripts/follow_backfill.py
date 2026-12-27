"""./run.sh --backfill with the app already running: asks it for the import and shows its progress."""
from __future__ import annotations

import sys
import time
from contextlib import closing
from datetime import timedelta

import httpx

from app import auth, backfill_job, db
from app.config import get_settings

OUTCOMES = {"done": "Import completed", "stopped": "Import stopped, what was downloaded is saved",
            "error": "Import stopped by an error"}
STEPS = ("Starting", "List", "Replies")


def show(text: str) -> None:
    """In a terminal it updates the line in place."""
    print(f"\r\033[K{text}" if sys.stdout.isatty() else text, end="" if sys.stdout.isatty() else "\n", flush=True)


def error(r: httpx.Response) -> str:
    detail = r.json()["detail"]
    return detail if isinstance(detail, str) else detail["message"]


def follow(http: httpx.Client, day: str) -> int:
    def state() -> dict:
        return http.get("/status").raise_for_status().json()["backfill"]

    try:
        state()
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        print(f"Support Tide is not answering on {http.base_url.host}:{http.base_url.port}: "
              "another program, or another version of it, may be using the port.")
        return 1
    r = http.post("/backfill", json={"from": day})
    b = state()
    if r.is_error:
        if not (b and b["running"]):
            print(f"Import not started: {error(r)}")
            return 1
        print(f"An import from {b['from']} is already running: here is how far it has got.")
    print("Ctrl+C stops the import; if you close the terminal it goes on.")
    last = ""
    while b["running"]:
        try:
            text = f"{STEPS[b['step']]} {backfill_job.describe(b)}" + (" · stopping: saving" if b["stopping"] else "")
            if text != last:
                show(text)
            last = text
            time.sleep(2)
            b = state()
        except KeyboardInterrupt:
            r = http.delete("/backfill", headers={"X-Requested-With": "support-tide"})
            if r.is_error:
                print(f"\n{error(r)}")
                return 1
            b = state()
    show(f"{OUTCOMES[b['outcome']]}: {backfill_job.describe(b)}\n")
    return {"done": 0, "stopped": 130}.get(b["outcome"], 1)


def main(transport: httpx.BaseTransport | None = None) -> int:
    day, port = sys.argv[1:]
    with closing(db.connect(get_settings().db_path)) as conn:
        admin = db.first_admin(conn)
        if admin is None:
            print(f"No administrator has chosen a password yet: sign in from the page as {auth.FIRST_ADMIN}, or create one with ./run.sh --admin NAME")
            return 1
        # whoever can read the database can already do anything: no password needed, and the session ends with the command
        token = auth.new_session(conn, admin["id"], timedelta(days=7))
        try:
            # trust_env: a proxy configured in the system is of no use for one's own computer
            with httpx.Client(base_url=f"http://127.0.0.1:{port}/api", timeout=30, trust_env=False,
                              cookies={auth.LOCAL_COOKIE: token}, transport=transport) as http:
                return follow(http, day)
        except httpx.HTTPError:
            print("\nThe app no longer answers: if it was closed, the import has stopped and saved.")
            return 1
        except ValueError:  # reply not in JSON: internal server error
            print("\nServer error: the details are in data/support-tide.log")
            return 1
        except KeyboardInterrupt:
            print()
            return 130
        finally:
            auth.end_session(conn, token)


if __name__ == "__main__":
    sys.exit(main())
