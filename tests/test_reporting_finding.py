import json

from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.harness import HarnessReport, ScenarioResult
from telemetry_checker.reporting.finding import to_dict, to_json


def ev(sql, callsite=None):
    return QueryEvent.create(sql, callsite=callsite)


def test_gateresult_to_dict_has_violations_and_callsites():
    events = [ev("SELECT * FROM t WHERE id=%d" % i, callsite="svc.py:1 in load")
              for i in range(3)]
    result = evaluate(events, GateConfig(nplusone_min_repeats=2, fail_on="nplusone"))
    d = to_dict(result)
    assert d["passed"] is False
    assert d["total_count"] == 3
    v = d["violations"][0]
    assert v["type"] == "nplusone"
    assert v["count"] == 3
    assert v["callsites"] == ["svc.py:1 in load"]
    assert "fingerprint" in v and "sample_sql" in v


def test_to_json_is_parseable():
    result = evaluate([ev("SELECT 1")], GateConfig())
    parsed = json.loads(to_json(result))
    assert parsed["passed"] is True
    assert parsed["total_count"] == 1


def test_harness_report_to_dict():
    r1 = evaluate([ev("SELECT 1")], GateConfig())
    report = HarnessReport([ScenarioResult("s1", r1)])
    d = to_dict(report)
    assert d["passed"] is True
    assert d["scenarios"][0]["name"] == "s1"
    assert d["scenarios"][0]["total_count"] == 1
