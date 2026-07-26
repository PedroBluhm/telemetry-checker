import json

from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.reporting.sarif import to_sarif, to_sarif_json


def ev(sql, callsite=None):
    return QueryEvent.create(sql, callsite=callsite)


def test_sarif_has_rules_and_result_with_physical_location():
    events = [ev("SELECT * FROM users WHERE id=%d" % i, callsite="src/svc.py:10 in load")
              for i in range(5)]
    result = evaluate(events, GateConfig(max_queries=10, nplusone_min_repeats=2))
    doc = to_sarif(result)
    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    rule_ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
    assert {"TC-COUNT", "TC-NPLUSONE"} <= rule_ids
    res = next(r for r in run["results"] if r["ruleId"] == "TC-NPLUSONE")
    loc = res["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "src/svc.py"
    assert loc["region"]["startLine"] == 10


def test_sarif_parses_windows_path_with_drive_letter():
    events = [ev("SELECT * FROM t WHERE id=%d" % i,
                 callsite=r"D:\Dev\app\svc.py:42 in load") for i in range(3)]
    result = evaluate(events, GateConfig(nplusone_min_repeats=2, fail_on="nplusone"))
    loc = to_sarif(result)["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == r"D:\Dev\app\svc.py"
    assert loc["region"]["startLine"] == 42


def test_sarif_json_parseable_and_empty_when_passing():
    result = evaluate([ev("SELECT 1")], GateConfig())
    parsed = json.loads(to_sarif_json(result))
    assert parsed["runs"][0]["results"] == []
