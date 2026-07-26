"""Adapter Django: usa o hook nativo ``connection.execute_wrapper()``.

O wrapper é chamado a cada query; medimos duração, capturamos o call-site e gravamos no
recorder ativo, sempre delegando a execução real.
"""

import time
from typing import Any, List, Optional

from ..core.callsite import capture
from ..core.events import QueryEvent
from ..core.recorder import record


class DjangoAdapter:
    def __init__(self, project_root: Optional[str] = None, using: Optional[str] = None) -> None:
        self.project_root = project_root
        self.using = using  # alias específico, ou None para todas as conexões
        self._cms: List[Any] = []

    def _wrapper(self, execute, sql, params, many, context):
        started = time.perf_counter()
        try:
            return execute(sql, params, many)
        finally:
            record(QueryEvent.create(
                sql,
                params=params,
                duration=time.perf_counter() - started,
                callsite=capture(project_root=self.project_root),
            ))

    def _connections(self):
        from django.db import connections

        if self.using is not None:
            return [connections[self.using]]
        return list(connections.all())

    def instrument(self) -> None:
        for conn in self._connections():
            cm = conn.execute_wrapper(self._wrapper)
            cm.__enter__()
            self._cms.append(cm)

    def uninstrument(self) -> None:
        for cm in reversed(self._cms):
            cm.__exit__(None, None, None)
        self._cms = []

    def __enter__(self) -> "DjangoAdapter":
        self.instrument()
        return self

    def __exit__(self, *exc) -> None:
        self.uninstrument()
