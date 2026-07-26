"""Relatório em markdown — o artefato legível para delegar o refactor.

Mostra status, contagem, os ofensores (shape normalizado + call-sites) e uma dica de fix.
"""

from typing import Any, List

from ..core.fingerprint import normalize
from ..core.gate import GateResult, Violation


def _status(passed: bool) -> str:
    return "✅ PASSOU" if passed else "❌ REPROVOU"


def _violation_md(v: Violation) -> str:
    lines: List[str] = []
    if v.type == "nplusone":
        lines.append(f"- **N+1** — query repetida {v.count}× (mesmo shape):")
        lines.append("")
        lines.append("  ```sql")
        lines.append("  " + normalize(v.sample_sql or ""))
        lines.append("  ```")
        if v.callsites:
            lines.append("  Call-sites:")
            for c in v.callsites:
                lines.append(f"  - `{c}`")
        lines.append("  _Dica:_ elimine o loop com eager loading / JOIN / `WHERE id IN (...)`.")
    else:
        lines.append(f"- **Contagem** — {v.message}")
        lines.append("  _Dica:_ reduza round trips (batch/JOIN, cache, selecione só o necessário).")
    return "\n".join(lines)


def _gateresult_md(result: GateResult, level: int = 2) -> str:
    h = "#" * level
    out = [f"{h} {_status(result.passed)} — {result.total_count} queries no escopo", ""]
    if result.violations:
        out.append(f"{'#' * (level + 1)} Violações")
        out.append("")
        for v in result.violations:
            out.append(_violation_md(v))
            out.append("")
    return "\n".join(out)


def to_markdown(obj: Any) -> str:
    if isinstance(obj, GateResult):
        return "# Relatório telemetry-checker\n\n" + _gateresult_md(obj)
    parts = [
        "# Relatório telemetry-checker (harness)",
        "",
        f"Status geral: {_status(obj.passed)}",
        "",
    ]
    for sr in obj.results:
        parts.append(f"## Cenário: {sr.name} — {_status(sr.result.passed)}")
        parts.append("")
        parts.append(_gateresult_md(sr.result, level=3))
        parts.append("")
    return "\n".join(parts)
