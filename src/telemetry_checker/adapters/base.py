"""Contrato comum dos adapters de instrumentação."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Adapter(Protocol):
    """Liga/desliga a captura de queries para uma tecnologia de acesso a dados."""

    def instrument(self) -> None: ...

    def uninstrument(self) -> None: ...


class NoOpAdapter:
    """Adapter nulo — para quando o handle já grava sozinho (ex.: proxy DB-API)."""

    def instrument(self) -> None:
        pass

    def uninstrument(self) -> None:
        pass
