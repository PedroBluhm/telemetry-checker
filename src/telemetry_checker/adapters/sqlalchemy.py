"""Adapter SQLAlchemy: escuta ``before/after_cursor_execute`` do Engine.

Especializa o núcleo usando o hook nativo do SQLAlchemy — nenhuma conexão precisa ser
envolvida manualmente; basta apontar o Engine.
"""

import time
from typing import Any, Optional

from sqlalchemy import event

from ..core.callsite import capture
from ..core.events import QueryEvent
from ..core.recorder import record

_START_KEY = "_telemetry_checker_start"


class SQLAlchemyAdapter:
    def __init__(self, engine: Any, project_root: Optional[str] = None) -> None:
        self.engine = engine
        self.project_root = project_root
        self._installed = False

    def _before(self, conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault(_START_KEY, []).append(time.perf_counter())

    def _after(self, conn, cursor, statement, parameters, context, executemany):
        stack = conn.info.get(_START_KEY) or [time.perf_counter()]
        started = stack.pop() if stack else time.perf_counter()
        record(QueryEvent.create(
            statement,
            params=parameters,
            duration=time.perf_counter() - started,
            callsite=capture(project_root=self.project_root),
        ))

    def instrument(self) -> None:
        if self._installed:
            return
        event.listen(self.engine, "before_cursor_execute", self._before)
        event.listen(self.engine, "after_cursor_execute", self._after)
        self._installed = True

    def uninstrument(self) -> None:
        if not self._installed:
            return
        event.remove(self.engine, "before_cursor_execute", self._before)
        event.remove(self.engine, "after_cursor_execute", self._after)
        self._installed = False

    def __enter__(self) -> "SQLAlchemyAdapter":
        self.instrument()
        return self

    def __exit__(self, *exc) -> None:
        self.uninstrument()
