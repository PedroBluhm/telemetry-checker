"""Adapter universal na camada DB-API 2.0 (PEP 249).

Envolve uma conexão para que todo ``execute``/``executemany`` — de qualquer driver ou ORM
que passe por baixo pela DB-API — vire um :class:`QueryEvent` gravado no recorder ativo.
É o ponto verdadeiramente agnóstico; os adapters de ORM apenas o especializam.
"""

import time
from typing import Any, Optional

from ..core.callsite import capture
from ..core.events import QueryEvent
from ..core.recorder import record


def _emit(sql: str, params: Any, started: float, project_root: Optional[str]) -> None:
    record(QueryEvent.create(
        sql,
        params=params,
        duration=time.perf_counter() - started,
        callsite=capture(project_root=project_root),
    ))


class _CursorProxy:
    def __init__(self, cursor: Any, project_root: Optional[str]) -> None:
        object.__setattr__(self, "_cursor", cursor)
        object.__setattr__(self, "_project_root", project_root)

    def execute(self, sql, params=None, *args, **kwargs):
        started = time.perf_counter()
        try:
            if params is None and not args:
                self._cursor.execute(sql)
            else:
                self._cursor.execute(sql, params, *args, **kwargs)
        finally:
            _emit(sql, params, started, self._project_root)
        return self

    def executemany(self, sql, seq_of_params, *args, **kwargs):
        started = time.perf_counter()
        try:
            self._cursor.executemany(sql, seq_of_params, *args, **kwargs)
        finally:
            _emit(sql, seq_of_params, started, self._project_root)
        return self

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def __iter__(self):
        return iter(self._cursor)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        close = getattr(self._cursor, "close", None)
        if close is not None:
            close()
        return False


class _ConnectionProxy:
    def __init__(self, conn: Any, project_root: Optional[str]) -> None:
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_project_root", project_root)

    def cursor(self, *args, **kwargs):
        return _CursorProxy(self._conn.cursor(*args, **kwargs), self._project_root)

    def execute(self, sql, params=None, *args, **kwargs):
        """Atalho de conexão (ex.: sqlite3) — grava e delega a um cursor real."""
        cur = self.cursor()
        return cur.execute(sql, params, *args, **kwargs)

    def executemany(self, sql, seq_of_params, *args, **kwargs):
        cur = self.cursor()
        return cur.executemany(sql, seq_of_params, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, *exc):
        return self._conn.__exit__(*exc)


def instrument_connection(conn: Any, project_root: Optional[str] = None) -> _ConnectionProxy:
    """Devolve um proxy transparente da conexão que grava cada query no recorder ativo."""
    return _ConnectionProxy(conn, project_root)
