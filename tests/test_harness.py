import sqlite3

from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.core.gate import GateConfig
from telemetry_checker.harness import (
    DatabaseProvider,
    HarnessReport,
    Scenario,
    http_scenario,
    run_harness,
)


class SqliteProvider(DatabaseProvider):
    def setup(self):
        raw = sqlite3.connect(":memory:")
        conn = instrument_connection(raw)
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany(
            "INSERT INTO users (id, name) VALUES (?, ?)",
            [(i, f"u{i}") for i in range(1, 51)],
        )
        return conn

    def teardown(self, handle):
        handle.close()


def naive(conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
    for uid in ids:
        conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def optimized(conn):
    conn.execute("SELECT * FROM users").fetchall()


def test_harness_flags_naive_and_passes_optimized():
    report = run_harness(
        [Scenario("list-users-naive", naive), Scenario("list-users-optimized", optimized)],
        SqliteProvider(),
        GateConfig(max_queries=10, nplusone_min_repeats=2),
    )
    assert isinstance(report, HarnessReport)
    assert report.passed is False
    by_name = {r.name: r.result for r in report.results}
    assert by_name["list-users-naive"].passed is False
    assert by_name["list-users-naive"].total_count == 51
    assert by_name["list-users-optimized"].passed is True


def test_scenario_budget_overrides_global_config():
    report = run_harness(
        [Scenario("naive", naive, budget=GateConfig(max_queries=100, nplusone_min_repeats=1000))],
        SqliteProvider(),
        GateConfig(max_queries=10),
    )
    assert report.results[0].result.passed is True


def test_each_scenario_gets_a_fresh_provider_setup():
    report = run_harness(
        [Scenario("a", optimized), Scenario("b", optimized)],
        SqliteProvider(),
        GateConfig(max_queries=10),
    )
    assert [r.result.total_count for r in report.results] == [1, 1]


def test_http_scenario_calls_client_and_is_measured():
    class FakeClient:
        def __init__(self, provider):
            self.provider = provider

        def request(self, method, path):
            # simula o endpoint fazendo um N+1 usando o handle do provider
            naive(self.provider.handle)

    class StatefulProvider(SqliteProvider):
        def setup(self):
            self.handle = super().setup()
            return self.handle

    provider = StatefulProvider()
    client = FakeClient(provider)
    report = run_harness(
        [http_scenario("GET /users", client, "GET", "/users")],
        provider,
        GateConfig(max_queries=10, nplusone_min_repeats=2),
    )
    assert report.results[0].result.passed is False
