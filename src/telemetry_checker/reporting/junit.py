"""Relatório JUnit XML — consumido como *test report* pela CI (GitHub, etc.).

Um ``<testcase>`` por cenário (ou um único para um GateResult avulso); ``<failure>`` quando
o gate reprova, com a lista de violações na mensagem.
"""

from typing import Any, List, Tuple
from xml.etree.ElementTree import Element, SubElement, tostring

from ..core.gate import GateResult


def _cases(obj: Any) -> List[Tuple[str, GateResult]]:
    if isinstance(obj, GateResult):
        return [("query-gate", obj)]
    return [(sr.name, sr.result) for sr in obj.results]


def _failure_text(result: GateResult) -> str:
    return "\n".join(f"[{v.type}] {v.message}" for v in result.violations)


def to_junit_xml(obj: Any) -> str:
    cases = _cases(obj)
    failures = sum(1 for _, r in cases if not r.passed)

    suites = Element("testsuites")
    suite = SubElement(
        suites,
        "testsuite",
        name="telemetry-checker",
        tests=str(len(cases)),
        failures=str(failures),
    )
    for name, result in cases:
        case = SubElement(
            suite, "testcase", classname="telemetry_checker", name=name
        )
        if not result.passed:
            failure = SubElement(
                case,
                "failure",
                message=f"{result.total_count} queries; {len(result.violations)} violação(ões)",
            )
            failure.text = _failure_text(result)
    return tostring(suites, encoding="unicode")
