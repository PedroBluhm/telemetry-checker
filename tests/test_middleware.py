import asyncio
import sqlite3

import pytest

from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.core.gate import GateConfig
from telemetry_checker.middleware import QueryBudgetExceeded
from telemetry_checker.middleware.asgi import ASGIQueryCounter
from telemetry_checker.middleware.wsgi import WSGIQueryCounter


def _seeded(n=50):
    conn = instrument_connection(sqlite3.connect(":memory:"))
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
    conn.executemany("INSERT INTO users (id) VALUES (?)", [(i,) for i in range(1, n + 1)])
    return conn


def _nplusone(conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
    for uid in ids:
        conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


# ---- ASGI ----

def _asgi_app(conn):
    async def app(scope, receive, send):
        _nplusone(conn)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})
    return app


def _run_asgi(mw):
    sent = []

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        sent.append(message)

    asyncio.run(mw({"type": "http", "method": "GET", "path": "/"}, receive, send))
    return sent


def test_asgi_adds_query_count_header_in_warn_mode():
    mw = ASGIQueryCounter(_asgi_app(_seeded()), config=GateConfig(max_queries=10), mode="warn")
    sent = _run_asgi(mw)
    start = next(m for m in sent if m["type"] == "http.response.start")
    headers = dict(start["headers"])
    assert headers[b"x-query-count"] == b"51"


def test_asgi_raise_mode_raises_over_budget():
    mw = ASGIQueryCounter(_asgi_app(_seeded()), config=GateConfig(max_queries=10), mode="raise")
    with pytest.raises(QueryBudgetExceeded):
        _run_asgi(mw)


def test_asgi_passes_non_http_scope_through():
    calls = []

    async def app(scope, receive, send):
        calls.append(scope["type"])

    mw = ASGIQueryCounter(app, config=GateConfig())
    asyncio.run(mw({"type": "lifespan"}, None, None))
    assert calls == ["lifespan"]


# ---- WSGI ----

def _wsgi_app(conn):
    def app(environ, start_response):
        _nplusone(conn)
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]
    return app


def test_wsgi_adds_query_count_header_in_warn_mode():
    mw = WSGIQueryCounter(_wsgi_app(_seeded()), config=GateConfig(max_queries=10), mode="warn")
    captured = {}

    def start_response(status, headers, exc_info=None):
        captured["headers"] = headers

    body = b"".join(mw({}, start_response))
    assert body == b"ok"
    assert ("X-Query-Count", "51") in captured["headers"]


def test_wsgi_raise_mode_raises_over_budget():
    mw = WSGIQueryCounter(_wsgi_app(_seeded()), config=GateConfig(max_queries=10), mode="raise")
    with pytest.raises(QueryBudgetExceeded):
        list(mw({}, lambda *a, **k: None))
