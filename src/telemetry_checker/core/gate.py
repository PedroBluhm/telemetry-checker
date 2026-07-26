"""O quality gate: configura limites, roda regras (Strategy) e emite um veredito.

- ``CountRule``  → reprova quando o total de queries no escopo passa de ``max_queries``.
- ``NPlusOneRule`` → reprova quando o mesmo fingerprint executa ≥ ``nplusone_min_repeats``.

``fail_on`` escolhe quais regras valem: ``count`` | ``nplusone`` | ``both``.
"""

from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence

from .events import QueryEvent
from .fingerprint import normalize


@dataclass(frozen=True)
class GateConfig:
    max_queries: int = 10
    nplusone_min_repeats: int = 2
    fail_on: str = "both"  # "count" | "nplusone" | "both"
    ignore: Sequence[str] = ()


@dataclass
class Violation:
    type: str  # "count" | "nplusone"
    count: int
    message: str
    fingerprint: Optional[str] = None
    sample_sql: Optional[str] = None
    callsites: List[object] = field(default_factory=list)


@dataclass
class GateResult:
    passed: bool
    total_count: int
    violations: List[Violation] = field(default_factory=list)


class Rule:
    """Interface de uma regra do gate (Strategy)."""

    def check(self, events: Sequence[QueryEvent], config: GateConfig) -> List[Violation]:
        raise NotImplementedError


class CountRule(Rule):
    def check(self, events, config):
        total = len(events)
        if total > config.max_queries:
            return [Violation(
                type="count",
                count=total,
                message=f"{total} queries no escopo excedem o limite de {config.max_queries}.",
            )]
        return []


class NPlusOneRule(Rule):
    def check(self, events, config):
        groups: dict = {}
        for ev in events:
            groups.setdefault(ev.fingerprint, []).append(ev)
        violations = []
        for fp, group in groups.items():
            if len(group) >= config.nplusone_min_repeats:
                callsites = []
                for ev in group:
                    if ev.callsite is not None and ev.callsite not in callsites:
                        callsites.append(ev.callsite)
                violations.append(Violation(
                    type="nplusone",
                    count=len(group),
                    message=(f"Query repetida {len(group)}x (mesmo fingerprint) — "
                             f"provável N+1."),
                    fingerprint=fp,
                    sample_sql=group[0].sql,
                    callsites=callsites,
                ))
        violations.sort(key=lambda v: v.count, reverse=True)
        return violations


def _as_events(events_or_recorder) -> List[QueryEvent]:
    events = getattr(events_or_recorder, "events", events_or_recorder)
    return list(events)


def _is_ignored(event: QueryEvent, ignore: Sequence[str]) -> bool:
    if not ignore:
        return False
    normalized = normalize(event.sql)
    return any(pat.lower() in normalized or pat == event.fingerprint for pat in ignore)


def _rules_for(fail_on: str) -> List[Rule]:
    if fail_on == "count":
        return [CountRule()]
    if fail_on == "nplusone":
        return [NPlusOneRule()]
    return [CountRule(), NPlusOneRule()]


def evaluate(events_or_recorder, config: Optional[GateConfig] = None) -> GateResult:
    config = config or GateConfig()
    events = [e for e in _as_events(events_or_recorder) if not _is_ignored(e, config.ignore)]
    violations: List[Violation] = []
    for rule in _rules_for(config.fail_on):
        violations.extend(rule.check(events, config))
    return GateResult(passed=not violations, total_count=len(events), violations=violations)
