"""Carrega ``GateConfig`` de ``[tool.telemetry_checker]`` no pyproject, com override por env.

Precedência: overrides explícitos > variáveis de ambiente > pyproject > defaults.
"""

import os
from typing import Any, Dict, Optional

from .core.gate import GateConfig

try:  # tomllib é stdlib no 3.11+; abaixo disso, config via env/overrides
    import tomllib  # type: ignore
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None

_ENV = "TELEMETRY_CHECKER_"


def _read_pyproject(path: Any) -> Dict[str, Any]:
    if tomllib is None:
        return {}
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    return data.get("tool", {}).get("telemetry_checker", {}) or {}


def _from_env() -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if (mx := os.environ.get(_ENV + "MAX_QUERIES")) is not None:
        out["max_queries"] = int(mx)
    if (rp := os.environ.get(_ENV + "NPLUSONE_MIN_REPEATS")) is not None:
        out["nplusone_min_repeats"] = int(rp)
    if (fo := os.environ.get(_ENV + "FAIL_ON")) is not None:
        out["fail_on"] = fo
    if (ig := os.environ.get(_ENV + "IGNORE")) is not None:
        out["ignore"] = [s.strip() for s in ig.split(",") if s.strip()]
    return out


def load_config(path: Optional[Any] = None, **overrides: Any) -> GateConfig:
    data: Dict[str, Any] = {}
    if path is not None and os.path.exists(path):
        data.update(_read_pyproject(path))
    data.update(_from_env())
    data.update({k: v for k, v in overrides.items() if v is not None})
    return GateConfig(
        max_queries=int(data.get("max_queries", 10)),
        nplusone_min_repeats=int(data.get("nplusone_min_repeats", 2)),
        fail_on=str(data.get("fail_on", "both")),
        ignore=tuple(data.get("ignore", ())),
    )
