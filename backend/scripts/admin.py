"""./run.sh --admin NAME: creates an administrator. If the name already exists it resets the password and removes 2FA,
e.g. for someone who forgot it or lost their phone."""
from __future__ import annotations

import sys
from contextlib import closing
from getpass import getpass

from app import auth, db
from app.config import get_settings


def main() -> int:
    name = " ".join(sys.argv[1:]).strip()
    if not 0 < len(name) <= 40:
        print("The name must have 1 to 40 characters")
        return 2
    with closing(db.connect(get_settings().db_path)) as conn:
        user = db.find_user(conn, name)
        print(f"New password for {user['name']}, who becomes an administrator, without 2FA." if user else f"New administrator: {name}.")
        try:
            password = getpass(f"Password (at least {auth.MIN_PASSWORD} characters and one symbol, e.g. ! - @ #, no spaces; it is not shown): ")
            if problem := auth.password_problem(name, password):
                print(problem.message)
                return 1
            if getpass("Repeat the password: ") != password:
                print("The two passwords are different")
                return 1
        except (KeyboardInterrupt, EOFError):
            print("\nCanceled")
            return 130
        hashed = auth.hash_password(password)
        with db.transaction(conn):  # everything is read again: a lot can happen while someone types a password
            unused = None if db.first_admin(conn) else db.find_user(conn, auth.FIRST_ADMIN)
            if user := db.find_user(conn, name):
                db.set_password(conn, user["id"], hashed, must_change=False)
                db.set_admin(conn, user["id"], True)
                db.delete_totp(conn, user["id"])
            else:
                user = db.create_user(conn, name, hashed, admin=True, must_change=False)
            if unused and unused["id"] != user["id"]:   # its temporary password is still written in the console or in the .env
                db.delete_user(conn, unused["id"])
                print(f"Removed the initial user {unused['name']}: it still had its temporary password.")
    print("Done: you can now sign in from the page.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
