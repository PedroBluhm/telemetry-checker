import xml.etree.ElementTree as ET

from telemetry_checker.core.events import QueryEvent
from telemetry_checker.core.gate import GateConfig, evaluate
from telemetry_checker.harness import HarnessReport, ScenarioResult
from telemetry_checker.reporting.junit import to_junit_xml


def ev(sql, callsite=None):
    return QueryEvent.create(sql, callsite=callsite)


def _suite(root):
    return root if root.tag == "testsuite" else root.find("testsuite")


def test_junit_one_testcase_per_scenario_with_failure():
    bad = evaluate([ev("SELECT * FROM t WHERE id=%d" % i, callsite="a.py:1 in f")
                    for i in range(3)], GateConfig(nplusone_min_repeats=2))
    good = evaluate([ev("SELECT 1")], GateConfig())
    report = HarnessReport([ScenarioResult("naive", bad), ScenarioResult("optimized", good)])

    root = ET.fromstring(to_junit_xml(report))
    suite = _suite(root)
    cases = suite.findall("testcase")
    assert len(cases) == 2
    naive = next(c for c in cases if c.get("name") == "naive")
    optimized = next(c for c in cases if c.get("name") == "optimized")
    assert naive.find("failure") is not None
    assert optimized.find("failure") is None
    assert suite.get("tests") == "2"
    assert suite.get("failures") == "1"


def test_junit_gateresult_single_testcase():
    result = evaluate([ev("SELECT 1")], GateConfig())
    root = ET.fromstring(to_junit_xml(result))
    suite = _suite(root)
    assert len(suite.findall("testcase")) == 1
    assert suite.get("failures") == "0"
