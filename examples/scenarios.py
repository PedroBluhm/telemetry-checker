"""Exemplo de spec de cenários para o harness / CLI.

Uso:  telemetry-checker run --scenarios examples.scenarios:spec --format sarif --out r.sarif

Cada ``*_spec`` é um callable que devolve ``(scenarios, provider)``. Aqui usamos um provider
sqlite em memória semeado, mas no seu projeto o provider entrega o banco de teste real.
"""

import sqlite3

from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.harness import DatabaseProvider, Scenario


class SqliteProvider(DatabaseProvider):
    """Banco descartável semeado — troque por um que devolva o banco de teste do projeto."""

    def setup(self):
        conn = instrument_connection(sqlite3.connect(":memory:"))
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany(
            "INSERT INTO users (id, name) VALUES (?, ?)",
            [(i, f"u{i}") for i in range(1, 51)],
        )
        return conn

    def teardown(self, handle):
        handle.close()


def list_users_naive(conn):
    """Anti-padrão N+1: uma query por usuário."""
    ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
    for uid in ids:
        conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def list_users_optimized(conn):
    """Uma query só."""
    conn.execute("SELECT * FROM users").fetchall()


def spec():
    """Cenário saudável — usado na CI deste repo para o gate passar (verde)."""
    return [Scenario("list-users-optimized", list_users_optimized)], SqliteProvider()


def demo_nplusone_spec():
    """Cenário com N+1 — para demonstrar o gate reprovando localmente."""
    return [Scenario("list-users-naive", list_users_naive)], SqliteProvider()
