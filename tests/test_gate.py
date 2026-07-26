from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.gate import GateConfig, GateResult, evaluate
from telemetry_checker.core.recorder import QueryRecorder


def make(sql, callsite=None):
    return QueryEvent.create(sql, callsite=callsite)


def test_passes_when_under_limit_and_no_repeats():
    result = evaluate([make("SELECT 1")], GateConfig(max_queries=10))
    assert isinstance(result, GateResult)
    assert result.passed is True
    assert result.total_count == 1
    assert result.violations == []


def test_count_violation_when_over_limit():
    events = [make(f"SELECT * FROM t{i}") for i in range(11)]  # fingerprints distintos
    result = evaluate(events, GateConfig(max_queries=10, fail_on="count"))
    assert result.passed is False
    count_v = [v for v in result.violations if v.type == "count"]
    assert len(count_v) == 1
    assert count_v[0].count == 11


def test_nplusone_violation_groups_by_fingerprint_and_keeps_callsites():
    events = [make("SELECT * FROM users WHERE id = %d" % i, callsite="svc.py:10 in load")
              for i in range(5)]
    result = evaluate(events, GateConfig(nplusone_min_repeats=2, fail_on="nplusone"))
    assert result.passed is False
    v = result.violations[0]
    assert v.type == "nplusone"
    assert v.count == 5
    assert v.fingerprint == events[0].fingerprint
    assert "svc.py:10 in load" in [str(c) for c in v.callsites]


def test_fail_on_count_suppresses_nplusone():
    events = [make("SELECT * FROM t WHERE id=%d" % i) for i in range(3)]
    result = evaluate(events, GateConfig(max_queries=10, nplusone_min_repeats=2, fail_on="count"))
    assert result.passed is True


def test_both_reports_count_and_nplusone():
    events = [make("SELECT * FROM t WHERE id=%d" % i) for i in range(12)]
    result = evaluate(events, GateConfig(max_queries=10, nplusone_min_repeats=2, fail_on="both"))
    assert {v.type for v in result.violations} == {"count", "nplusone"}


def test_ignore_excludes_matching_queries_from_count():
    events = [make("SELECT * FROM django_migrations"),
              make("SELECT * FROM users WHERE id=1")]
    result = evaluate(events, GateConfig(max_queries=10, ignore=("django_migrations",)))
    assert result.total_count == 1


def test_evaluate_accepts_a_recorder():
    rec = QueryRecorder()
    rec.record(make("SELECT 1"))
    result = evaluate(rec, GateConfig())
    assert result.total_count == 1
