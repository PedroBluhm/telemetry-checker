"""Middleware WSGI (Flask/Django): conta queries por request.

Envolve ``start_response`` para injetar ``X-Query-Count`` e aplicar o gate no momento em que
a view produz a resposta (todas as queries do handler já executaram). ``warn`` loga;
``raise`` levanta :class:`QueryBudgetExceeded`.
"""

import logging
from typing import Optional

from ..core.gate import GateConfig, evaluate
from ..core.recorder import RecordingSession
from ..reporting.markdown import to_markdown
from . import QueryBudgetExceeded

_logger = logging.getLogger("telemetry_checker")


class WSGIQueryCounter:
    def __init__(self, app, config: Optional[GateConfig] = None, mode: str = "warn",
                 header: str = "X-Query-Count") -> None:
        self.app = app
        self.config = config or GateConfig()
        self.mode = mode
        self.header = header

    def __call__(self, environ, start_response):
        with RecordingSession() as rec:
            def start_response_wrapper(status, headers, exc_info=None):
                verdict = evaluate(rec, self.config)
                headers = list(headers) + [(self.header, str(verdict.total_count))]
                if not verdict.passed:
                    report = to_markdown(verdict)
                    if self.mode == "raise":
                        raise QueryBudgetExceeded(report)
                    _logger.warning("telemetry-checker: request excedeu o orçamento\n%s",
                                    report)
                return start_response(status, headers, exc_info)

            # materializa o corpo dentro da sessão para contar queries feitas na iteração
            return list(self.app(environ, start_response_wrapper))
