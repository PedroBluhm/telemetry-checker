from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.harness import HarnessReport, ScenarioResult
from telemetry_checker.reporting.markdown import to_markdown


def ev(sql, callsite=None):
    return QueryEvent.create(sql, callsite=callsite)


def test_markdown_reports_offender_with_callsite_sql_and_hint():
    events = [ev("SELECT * FROM users WHERE id = %d" % i, callsite="svc.py:10 in load")
              for i in range(50)]
    result = evaluate(events, GateConfig(max_queries=10, nplusone_min_repeats=2))
    md = to_markdown(result)
    assert "REPROVOU" in md
    assert "51" not in md  # total é 50 aqui
    assert "svc.py:10 in load" in md
    assert "select * from users where id = ?" in md.lower()
    assert "N+1" in md
    assert "eager" in md.lower() or "join" in md.lower() or "in (" in md.lower()


def test_markdown_pass_is_clear():
    md = to_markdown(evaluate([ev("SELECT 1")], GateConfig()))
    assert "PASSOU" in md


def test_markdown_harness_has_section_per_scenario():
    bad = evaluate([ev("SELECT * FROM t WHERE id=%d" % i, callsite="a.py:1 in f")
                    for i in range(3)], GateConfig(nplusone_min_repeats=2))
    good = evaluate([ev("SELECT 1")], GateConfig())
    report = HarnessReport([ScenarioResult("naive", bad), ScenarioResult("optimized", good)])
    md = to_markdown(report)
    assert "naive" in md
    assert "optimized" in md
