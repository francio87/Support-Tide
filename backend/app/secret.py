"""Encrypts the API key saved from the Settings page.

The secret is random and is kept in a file next to the database, with the same name plus `.key`: a copy of the database alone
is not enough to read the key. No salt or hash: those are for passwords, which are never read back; this one is sent to Freshdesk.
"""
from __future__ import annotations

import logging
import os
from contextlib import suppress
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("app")


def _new(path: Path) -> Path:
    return path.with_name(f"{path.name}.new")


def write_new(path: Path, data: bytes) -> Path:
    """Writes next to `path` a file only its owner can read, which takes its place with replace(): if writing fails,
    e.g. because the disk is full, the previous one stays intact."""
    new = _new(path)
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return new


def _path(db_path: Path) -> Path:
    return db_path.with_name(f"{db_path.name}.key")


def encrypt(db_path: Path, text: str) -> str:
    """With a new secret every time, so the current one does not open old copies of the database. The previous one stays
    until decrypt() reads the key back with the new one: if saving the database fails, nothing is lost."""
    key = Fernet.generate_key()
    write_new(_path(db_path), key)
    return Fernet(key).encrypt(text.encode()).decode()


def decrypt(db_path: Path, token: str) -> str | None:
    """`token` as it is in the database. None if the secret is missing or is not the right one, e.g. if only the database was copied."""
    path = _path(db_path)
    for file in (_new(path), path):
        with suppress(OSError, ValueError, InvalidToken):
            text = Fernet(file.read_bytes()).decrypt(token).decode()
            file.replace(path)  # if it is the new one, the database already uses it: this removes the previous one
            return text
    log.warning("The API key saved from the page cannot be read (%s is missing or has changed): enter it again in Settings", path.name)
    return None
