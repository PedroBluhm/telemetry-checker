"""Relatório SARIF 2.1.0 — vira *annotations* inline no diff do PR (GitHub code scanning).

Cada violação vira um ``result`` apontando para as regras ``TC-COUNT`` / ``TC-NPLUSONE``;
os call-sites viram ``physicalLocation`` (arquivo + linha), onde o GitHub ancora a annotation.
"""

import json
from typing import Any, List, Optional, Tuple

from ..core.gate import GateResult, Violation

_SCHEMA = "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json"

_RULES = [
    {"id": "TC-COUNT", "name": "QueryCountBudget",
     "shortDescription": {"text": "Total de queries excede o limite do escopo."}},
    {"id": "TC-NPLUSONE", "name": "NPlusOne",
     "shortDescription": {"text": "Mesma query repetida em loop (provável N+1)."}},
]

_RULE_BY_TYPE = {"count": "TC-COUNT", "nplusone": "TC-NPLUSONE"}


def _parse_callsite(callsite: Any) -> Optional[Tuple[str, int]]:
    """Extrai (uri, linha) de um Frame ou string "arquivo:linha in func" (tolera drive C:\\)."""
    filename = getattr(callsite, "filename", None)
    lineno = getattr(callsite, "lineno", None)
    if filename is not None and lineno is not None:
        return filename, int(lineno)
    text = str(callsite)
    head, _, _func = text.partition(" in ")
    uri, sep, line = head.rpartition(":")
    if not sep or not line.strip().isdigit():
        return None
    return uri, int(line)


def _locations(v: Violation) -> List[dict]:
    locations = []
    for c in v.callsites:
        parsed = _parse_callsite(c)
        if parsed is None:
            continue
        uri, line = parsed
        locations.append({
            "physicalLocation": {
                "artifactLocation": {"uri": uri},
                "region": {"startLine": line},
            }
        })
    return locations


def _result(v: Violation) -> dict:
    entry = {
        "ruleId": _RULE_BY_TYPE.get(v.type, "TC-COUNT"),
        "level": "error",
        "message": {"text": v.message},
    }
    locations = _locations(v)
    if locations:
        entry["locations"] = locations
    return entry


def _all_violations(obj: Any):
    if isinstance(obj, GateResult):
        return list(obj.violations)
    violations = []
    for sr in obj.results:
        violations.extend(sr.result.violations)
    return violations


def to_sarif(obj: Any) -> dict:
    results = [_result(v) for v in _all_violations(obj)]
    return {
        "$schema": _SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "telemetry-checker",
                "informationUri": "https://github.com/PedroBluhm/telemetry-checker",
                "rules": _RULES,
            }},
            "results": results,
        }],
    }


def to_sarif_json(obj: Any, indent: int = 2) -> str:
    return json.dumps(to_sarif(obj), indent=indent, ensure_ascii=False)
