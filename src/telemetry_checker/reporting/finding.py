"""Serialização de vereditos (GateResult / HarnessReport) em dict/JSON com schema estável."""

import json
from typing import Any, Dict

from ..core.gate import GateResult, Violation


def _violation_to_dict(v: Violation) -> Dict[str, Any]:
    return {
        "type": v.type,
        "count": v.count,
        "message": v.message,
        "fingerprint": v.fingerprint,
        "sample_sql": v.sample_sql,
        "callsites": [str(c) for c in v.callsites],
    }


def _gateresult_to_dict(result: GateResult) -> Dict[str, Any]:
    return {
        "passed": result.passed,
        "total_count": result.total_count,
        "violations": [_violation_to_dict(v) for v in result.violations],
    }


def to_dict(obj: Any) -> Dict[str, Any]:
    """Converte um GateResult ou HarnessReport em dict serializável."""
    if isinstance(obj, GateResult):
        return _gateresult_to_dict(obj)
    # HarnessReport (duck-typed: possui .results e .passed)
    scenarios = []
    for sr in obj.results:
        entry = {"name": sr.name}
        entry.update(_gateresult_to_dict(sr.result))
        scenarios.append(entry)
    return {"passed": obj.passed, "scenarios": scenarios}


def to_json(obj: Any, indent: int = 2) -> str:
    return json.dumps(to_dict(obj), indent=indent, ensure_ascii=False)


def _gateresult_from_dict(d: Dict[str, Any]) -> GateResult:
    violations = [
        Violation(
            type=v["type"],
            count=v["count"],
            message=v["message"],
            fingerprint=v.get("fingerprint"),
            sample_sql=v.get("sample_sql"),
            callsites=list(v.get("callsites", [])),
        )
        for v in d.get("violations", [])
    ]
    return GateResult(passed=d["passed"], total_count=d["total_count"], violations=violations)


def from_dict(d: Dict[str, Any]) -> Any:
    """Reconstrói um GateResult ou HarnessReport a partir do dict (round-trip do JSON)."""
    if "scenarios" in d:
        from ..harness import HarnessReport, ScenarioResult

        results = [ScenarioResult(s["name"], _gateresult_from_dict(s)) for s in d["scenarios"]]
        return HarnessReport(results)
    return _gateresult_from_dict(d)
