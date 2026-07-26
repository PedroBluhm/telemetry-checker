"""Plugin pytest do telemetry-checker.

Fornece:
- o marker ``@pytest.mark.query_budget(max=10, nplusone=2, fail_on="both")`` que envolve o
  teste inteiro num orçamento de queries e reprova ao estourar;
- a fixture ``assert_max_queries`` — um context manager para medir um bloco específico.

A captura depende de haver instrumentação ativa (proxy DB-API, ou um adapter SQLAlchemy/
Django instalado numa fixture do projeto). Fora disso, nada é gravado (gate passa vazio).
"""

from contextlib import contextmanager

import pytest

from .core.gate import GateConfig, evaluate
from .core.recorder import RecordingSession
from .reporting.markdown import to_markdown


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "query_budget(max, nplusone, fail_on): orçamento de queries do teste "
        "(reprova ao exceder o limite ou detectar N+1).",
    )


def _config_from_marker(marker) -> GateConfig:
    return GateConfig(
        max_queries=marker.kwargs.get("max", 10),
        nplusone_min_repeats=marker.kwargs.get("nplusone", 2),
        fail_on=marker.kwargs.get("fail_on", "both"),
    )


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """Envolve o corpo do teste marcado num orçamento; reprova na fase de *call*."""
    marker = item.get_closest_marker("query_budget")
    if marker is None:
        return (yield)
    with RecordingSession() as rec:
        result_value = yield  # se o teste em si falhar, propaga aqui e pula a avaliação
    verdict = evaluate(rec, _config_from_marker(marker))
    if not verdict.passed:
        raise pytest.fail.Exception(to_markdown(verdict))
    return result_value


@pytest.fixture
def assert_max_queries():
    """Retorna um context manager: ``with assert_max_queries(10): ...``."""

    @contextmanager
    def _factory(max_queries=10, nplusone_min_repeats=2, fail_on="both"):
        cfg = GateConfig(
            max_queries=max_queries,
            nplusone_min_repeats=nplusone_min_repeats,
            fail_on=fail_on,
        )
        with RecordingSession() as rec:
            yield rec
        result = evaluate(rec, cfg)
        if not result.passed:
            pytest.fail(to_markdown(result), pytrace=False)

    return _factory
