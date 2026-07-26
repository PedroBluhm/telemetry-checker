import sqlite3

from telemetry_checker.adapters.dbapi import instrument_connection
from telemetry_checker.core.fingerprint import fingerprint
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.core.recorder import RecordingSession


def _seeded(n_users=50):
    raw = sqlite3.connect(":memory:")
    conn = instrument_connection(raw)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany(
        "INSERT INTO users (id, name) VALUES (?, ?)",
        [(i, f"u{i}") for i in range(1, n_users + 1)],
    )
    return conn


def test_cursor_execute_recorded_only_inside_session():
    conn = _seeded(n_users=1)
    with RecordingSession() as rec:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE id = ?", (1,))
        rows = cur.fetchall()
    assert rows == [(1, "u1")]
    assert rec.count == 1
    assert rec.events[0].fingerprint == fingerprint("SELECT * FROM users WHERE id = ?")


def test_connection_shortcut_execute_is_recorded():
    conn = _seeded(n_users=1)
    with RecordingSession() as rec:
        conn.execute("SELECT COUNT(*) FROM users").fetchone()
    assert rec.count == 1


def test_executemany_recorded_once_with_batch_size():
    conn = _seeded(n_users=1)
    with RecordingSession() as rec:
        conn.executemany("INSERT INTO users (id, name) VALUES (?, ?)", [(9, "x"), (10, "y")])
    assert rec.count == 1
    assert rec.events[0].params_count == 2


def test_dbapi_detects_nplusone_in_seeded_loop():
    conn = _seeded(n_users=50)
    with RecordingSession() as rec:
        ids = [r[0] for r in conn.execute("SELECT id FROM users").fetchall()]
        for uid in ids:  # o clássico N+1
            conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()

    result = evaluate(rec, GateConfig(max_queries=10, nplusone_min_repeats=2))
    assert result.passed is False
    assert result.total_count == 51  # 1 listagem + 50 individuais
    nplus = [v for v in result.violations if v.type == "nplusone"]
    assert any(v.count == 50 for v in nplus)
    # o call-site aponta para este arquivo de teste (a linha do loop)
    offender = next(v for v in nplus if v.count == 50)
    assert any("test_dbapi_adapter.py" in str(c) for c in offender.callsites)


def test_optimized_single_query_passes():
    conn = _seeded(n_users=50)
    with RecordingSession() as rec:
        conn.execute("SELECT * FROM users").fetchall()  # 1 query só
    result = evaluate(rec, GateConfig(max_queries=10, nplusone_min_repeats=2))
    assert result.passed is True
    assert result.total_count == 1
