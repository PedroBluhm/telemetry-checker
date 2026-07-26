"""Sink de eventos por escopo, seguro em async/threads via ``contextvars``.

Todos os adapters chamam :func:`record`; a casca ativa (pytest/middleware/harness) abre um
:class:`RecordingSession` que instala um :class:`QueryRecorder` no ``ContextVar`` corrente.
Fora de qualquer sessão, ``record`` é no-op — instrumentar não vaza para código não medido.
"""

from contextvars import ContextVar
from typing import List, Optional

from .events import QueryEvent

_active: ContextVar[Optional["QueryRecorder"]] = ContextVar(
    "telemetry_checker_recorder", default=None
)


class QueryRecorder:
    def __init__(self) -> None:
        self.events: List[QueryEvent] = []

    def record(self, event: QueryEvent) -> None:
        self.events.append(event)

    @property
    def count(self) -> int:
        return len(self.events)


def active_recorder() -> Optional[QueryRecorder]:
    return _active.get()


def record(event: QueryEvent) -> None:
    recorder = _active.get()
    if recorder is not None:
        recorder.record(event)


class RecordingSession:
    """Context manager que ativa um :class:`QueryRecorder` no escopo corrente."""

    def __init__(self, recorder: Optional[QueryRecorder] = None) -> None:
        self.recorder = recorder if recorder is not None else QueryRecorder()
        self._token = None

    def __enter__(self) -> QueryRecorder:
        self._token = _active.set(self.recorder)
        return self.recorder

    def __exit__(self, exc_type, exc, tb) -> None:
        _active.reset(self._token)
