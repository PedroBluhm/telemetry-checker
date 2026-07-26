"""Cenários do harness: uma unidade de exercício com orçamento opcional próprio.

O núcleo é um único :class:`Scenario` (nome + ``exercise(handle)`` + budget). As três formas
de exercitar são apenas corpos diferentes de ``exercise``:
  - **funções/repos**: ``Scenario("x", lambda h: service.list(h))``
  - **HTTP**: :func:`http_scenario` (bate numa rota via test client)
  - **testes pytest existentes**: cobertos pela casca pytest (marker/fixture), não pelo runner.
"""

from dataclasses import dataclass
from typing import Any, Callable, Optional

from ..core.gate import GateConfig


@dataclass
class Scenario:
    name: str
    exercise: Callable[[Any], Any]
    budget: Optional[GateConfig] = None


def http_scenario(
    name: str,
    client: Any,
    method: str,
    path: str,
    budget: Optional[GateConfig] = None,
) -> Scenario:
    """Cenário que exercita uma rota HTTP via ``client.request(method, path)``."""

    def exercise(handle: Any) -> Any:
        return client.request(method, path)

    return Scenario(name=name, exercise=exercise, budget=budget)
