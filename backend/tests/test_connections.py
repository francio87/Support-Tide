"""The server as a visitor meets it, on a real port: what TestClient skips."""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn

from app import connections, main
from .conftest import logged_in


@pytest.fixture()
def server(settings, monkeypatch):
    monkeypatch.setattr(connections, "PATIENCE", .3)
    s = uvicorn.Server(uvicorn.Config(main.app, port=0, http=connections.Protocol, ws="none", lifespan="off", log_config=None))
    thread = threading.Thread(target=s.run)
    thread.start()
    while not s.started:
        time.sleep(.01)
    yield s.servers[0].sockets[0].getsockname()[1]
    s.should_exit = True
    thread.join()


LOGIN = b"POST /api/login HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"


@pytest.mark.parametrize("sent", [b"", b"GET / HT", b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nX: ", LOGIN % 50 + b'{"na'])
def test_who_stops_halfway_is_disconnected(server, sent):
    async def wait():
        reader, writer = await asyncio.open_connection("127.0.0.1", server)
        writer.write(sent)
        started = time.monotonic()
        try:
            await asyncio.wait_for(reader.read(), 5)
        except ConnectionResetError:
            pass
        writer.close()
        return time.monotonic() - started
    assert .2 < asyncio.run(wait()) < 3


def test_who_is_slow_but_goes_on_is_served(server):
    async def visit():
        reader, writer = await asyncio.open_connection("127.0.0.1", server)
        body = b'{"name": "x", "password": "y"}'
        for piece in (LOGIN % len(body), body[:10], body[10:]):
            writer.write(piece)
            await asyncio.sleep(.25)
        answer = await asyncio.wait_for(reader.readline(), 5)
        writer.close()
        return answer
    assert b" 401 " in asyncio.run(visit())


def test_a_body_too_large_is_refused_even_without_its_length(server):
    for body in (b"x" * 100_000, (b"x" * 50_000 for _ in range(2))):
        assert httpx.post(f"http://127.0.0.1:{server}/api/login", content=body, headers={"content-type": "application/json"}).status_code == 413


def test_who_sends_many_heavy_requests_does_not_hold_up_the_others(server, monkeypatch):
    order, sent, go, real = [], [], threading.Event(), main._parse_range

    def slow(from_, to):
        order.append(from_)
        go.wait(5)
        return real(from_, to)
    monkeypatch.setattr(main, "_parse_range", slow)
    many, one = (logged_in(name, admin=False).headers["cookie"] for name in ("many", "one"))

    def until(done):  # not a fixed time: on a slow computer the request may not be there yet
        end = time.monotonic() + 5
        while not done():
            assert time.monotonic() < end
            time.sleep(.005)

    def in_line():
        return sum(s.borrowed_tokens + s.tasks_waiting for s in [turn.statistics() for turn in list(main._turns.values())])
    with ThreadPoolExecutor(7) as pool:
        def ask(who, path):
            sent.append(pool.submit(httpx.get, f"http://127.0.0.1:{server}/api/{path}", headers={"cookie": who}, timeout=10))
            until(lambda: in_line() == len(sent))
        for i, path in enumerate(("work", "handovers", "global", "heatmap", "export.csv", "work/long"), 1):
            ask(many, f"{path}?from=2026-12-0{i}&to=2026-12-09")
        ask(one, "global?from=2026-12-07&to=2026-12-09")
        until(lambda: main._few.statistics().tasks_waiting == 1)  # the one of the other person
        assert len(order) == 2
        go.set()
        assert {s.result().status_code for s in sent} == {200}
    assert "2026-12-07" in order[:4] and len(order) == 7
