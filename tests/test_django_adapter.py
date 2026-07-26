import django
from django.conf import settings


def _setup_django():
    if not settings.configured:
        settings.configure(
            DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
            INSTALLED_APPS=[],
        )
        django.setup()


def _seed(n=50):
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        cur.executemany(
            "INSERT INTO users (id, name) VALUES (%s, %s)",
            [(i, f"u{i}") for i in range(1, n + 1)],
        )


def test_django_adapter_detects_nplusone():
    _setup_django()
    from django.db import connection

    from telemetry_checker.adapters.django import DjangoAdapter
    from telemetry_checker.core.gate import GateConfig, evaluate
    from telemetry_checker.core.recorder import RecordingSession

    adapter = DjangoAdapter()
    adapter.instrument()
    try:
        _seed(50)  # fora da sessão → não gravado
        with RecordingSession() as rec, connection.cursor() as cur:
            cur.execute("SELECT id FROM users")
            ids = [r[0] for r in cur.fetchall()]
            for uid in ids:
                cur.execute("SELECT * FROM users WHERE id = %s", (uid,))
                cur.fetchone()
    finally:
        adapter.uninstrument()

    result = evaluate(rec, GateConfig(max_queries=10))
    assert result.passed is False
    assert result.total_count == 51
    assert any(v.type == "nplusone" and v.count == 50 for v in result.violations)


def test_django_uninstrument_stops_recording():
    _setup_django()
    from django.db import connection

    from telemetry_checker.adapters.django import DjangoAdapter
    from telemetry_checker.core.recorder import RecordingSession

    adapter = DjangoAdapter()
    adapter.instrument()
    adapter.uninstrument()
    with RecordingSession() as rec, connection.cursor() as cur:
        cur.execute("SELECT 1")
    assert rec.count == 0
