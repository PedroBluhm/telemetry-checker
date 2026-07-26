import sqlalchemy as sa

from telemetry_checker.adapters.sqlalchemy import SQLAlchemyAdapter
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.core.recorder import RecordingSession


def _seed(engine, n=50):
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)"))
        for i in range(1, n + 1):
            conn.execute(
                sa.text("INSERT INTO users (id, name) VALUES (:id, :name)"),
                {"id": i, "name": f"u{i}"},
            )


def test_sqlalchemy_records_and_detects_nplusone():
    engine = sa.create_engine("sqlite:///:memory:")
    _seed(engine, 50)
    adapter = SQLAlchemyAdapter(engine)
    adapter.instrument()
    try:
        with RecordingSession() as rec, engine.connect() as conn:
            ids = [r[0] for r in conn.execute(sa.text("SELECT id FROM users")).fetchall()]
            for uid in ids:
                conn.execute(
                    sa.text("SELECT * FROM users WHERE id = :id"), {"id": uid}
                ).fetchone()
    finally:
        adapter.uninstrument()

    result = evaluate(rec, GateConfig(max_queries=10))
    assert result.passed is False
    assert result.total_count == 51
    assert any(v.type == "nplusone" and v.count == 50 for v in result.violations)


def test_uninstrument_stops_recording():
    engine = sa.create_engine("sqlite:///:memory:")
    adapter = SQLAlchemyAdapter(engine)
    adapter.instrument()
    adapter.uninstrument()
    with RecordingSession() as rec, engine.connect() as conn:
        conn.execute(sa.text("SELECT 1"))
    assert rec.count == 0


def test_adapter_works_as_context_manager():
    engine = sa.create_engine("sqlite:///:memory:")
    with SQLAlchemyAdapter(engine):
        with RecordingSession() as rec, engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
    assert rec.count == 1
