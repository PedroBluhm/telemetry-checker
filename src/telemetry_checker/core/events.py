"""``QueryEvent``: uma execução de SQL observada, já com fingerprint e call-site."""

import time
from dataclasses import dataclass, field
from typing import Any, Optional

from .fingerprint import fingerprint as _fingerprint


def _count_params(params: Any) -> int:
    if params is None:
        return 0
    try:
        return len(params)
    except TypeError:
        return 0


@dataclass(frozen=True)
class QueryEvent:
    sql: str
    fingerprint: str
    params_count: int = 0
    duration: float = 0.0
    callsite: Optional[Any] = None
    started_at: float = field(default=0.0)

    @classmethod
    def create(
        cls,
        sql: str,
        params: Any = None,
        duration: float = 0.0,
        callsite: Optional[Any] = None,
        started_at: Optional[float] = None,
    ) -> "QueryEvent":
        return cls(
            sql=sql,
            fingerprint=_fingerprint(sql),
            params_count=_count_params(params),
            duration=duration,
            callsite=callsite,
            started_at=time.time() if started_at is None else started_at,
        )
