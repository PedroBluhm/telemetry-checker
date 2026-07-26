"""Runner do harness: envolve a gravação em volta de cada cenário e aplica o gate.

Por cenário: ``provider.setup`` (banco semeado) → instrumenta o adapter → executa o
``exercise`` dentro de um :class:`RecordingSession` → avalia o gate (budget do cenário ou o
global) → ``provider.teardown``. A instrumentação é ativada antes da sessão, então o *seed*
feito no ``setup`` não é contado (grava só o que o cenário exercita).
"""

from typing import Iterable, Optional

from ..core.gate import GateConfig, evaluate
from ..core.recorder import RecordingSession
from .provider import DatabaseProvider
from .report import HarnessReport, ScenarioResult
from .scenario import Scenario


def run_harness(
    scenarios: Iterable[Scenario],
    provider: DatabaseProvider,
    config: Optional[GateConfig] = None,
) -> HarnessReport:
    config = config or GateConfig()
    results = []
    for sc in scenarios:
        handle = provider.setup()
        adapter = provider.adapter(handle)
        adapter.instrument()
        try:
            with RecordingSession() as rec:
                sc.exercise(handle)
        finally:
            adapter.uninstrument()
            provider.teardown(handle)
        results.append(ScenarioResult(sc.name, evaluate(rec, sc.budget or config)))
    return HarnessReport(results)
