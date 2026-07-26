"""Harness funcional: roda cenários contra o banco de teste do projeto e caça N+1."""

from .provider import DatabaseProvider
from .report import HarnessReport, ScenarioResult
from .runner import run_harness
from .scenario import Scenario, http_scenario

__all__ = [
    "DatabaseProvider",
    "HarnessReport",
    "ScenarioResult",
    "Scenario",
    "http_scenario",
    "run_harness",
]
