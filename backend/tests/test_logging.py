import dataclasses
import logging

import pytest

from app.logging_setup import apply_logging, setup_logging
from tests.test_sync import SETTINGS


@pytest.mark.parametrize("level, shown", [("INFO", [404, 500]), ("DEBUG", [200, 304, 404, 500])])
def test_successful_page_requests_are_logged_only_in_debug(tmp_path, monkeypatch, level, shown):
    root, access, httpx = (logging.getLogger(n) for n in (None, "uvicorn.access", "httpx"))
    levels = root.level, httpx.level
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "_support_tide", False, raising=False)
    monkeypatch.setattr(access, "filters", [])
    try:
        setup_logging(dataclasses.replace(SETTINGS, db_path=tmp_path / "t.db", log_level=level))
        records = [access.makeRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                     ("127.0.0.1:1", "GET", "/api/status", "1.1", status), None)
                   for status in (200, 304, 404, 500)]
        assert [r.args[4] for r in records if access.filter(r)] == shown
        apply_logging(dataclasses.replace(SETTINGS, log_level="DEBUG"))     # changed from the page, without a restart
        assert all(access.filter(r) for r in records) and root.level == logging.DEBUG
    finally:
        root.setLevel(levels[0])
        httpx.setLevel(levels[1])
