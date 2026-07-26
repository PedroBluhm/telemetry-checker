"""Middleware ASGI (Starlette/FastAPI): conta queries por request.

Abre um :class:`RecordingSession` em volta do request, injeta ``X-Query-Count`` no
``http.response.start`` e, se o gate reprovar, loga (``warn``) ou levanta
:class:`QueryBudgetExceeded` (``raise``). A captura exige instrumentação ativa (proxy
DB-API, ou adapter SQLAlchemy/Django instalado na app).
"""

import logging
from typing import Optional

from ..core.gate import GateConfig, evaluate
from ..core.recorder import RecordingSession
from ..reporting.markdown import to_markdown
from . import QueryBudgetExceeded

_logger = logging.getLogger("telemetry_checker")


class ASGIQueryCounter:
    def __init__(self, app, config: Optional[GateConfig] = None, mode: str = "warn",
                 header: str = "X-Query-Count") -> None:
        self.app = app
        self.config = config or GateConfig()
        self.mode = mode
        self._header = header.lower().encode()

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        with RecordingSession() as rec:
            async def send_wrapper(message):
                if message["type"] == "http.response.start":
                    verdict = evaluate(rec, self.config)
                    headers = list(message.get("headers", []))
                    headers.append((self._header, str(verdict.total_count).encode()))
                    message = {**message, "headers": headers}
                    if not verdict.passed:
                        report = to_markdown(verdict)
                        if self.mode == "raise":
                            raise QueryBudgetExceeded(report)
                        _logger.warning("telemetry-checker: request excedeu o orçamento\n%s",
                                        report)
                await send(message)

            await self.app(scope, receive, send_wrapper)
