"""Agregação dos vereditos por cenário do harness."""

from dataclasses import dataclass, field
from typing import List

from ..core.gate import GateResult


@dataclass
class ScenarioResult:
    name: str
    result: GateResult


@dataclass
class HarnessReport:
    results: List[ScenarioResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.result.passed for r in self.results)
