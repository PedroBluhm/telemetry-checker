"""Contrato do provedor de banco descartável para o harness.

O **projeto** injeta seu próprio banco de teste (já semeado) implementando ``setup``. Se o
handle não grava sozinho (SQLAlchemy/Django), sobrescreva ``adapter`` para devolver o adapter
adequado; para um proxy DB-API (que já grava), o padrão :class:`NoOpAdapter` basta.
"""

from typing import Any

from ..adapters.base import NoOpAdapter


class DatabaseProvider:
    def setup(self) -> Any:
        """Provisiona e semeia o banco; retorna o *handle* que os cenários usam."""
        raise NotImplementedError

    def adapter(self, handle: Any):
        """Retorna o adapter que instrumenta ``handle`` (padrão: nenhum)."""
        return NoOpAdapter()

    def teardown(self, handle: Any) -> None:
        """Limpa o banco/conexão ao fim do cenário."""
        pass
