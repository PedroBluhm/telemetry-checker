"""Captura do *call-site*: o ponto no código da aplicação que originou uma query.

Anda a pilha e devolve o frame de app mais próximo, pulando o próprio telemetry_checker,
a stdlib e pacotes instalados (site-packages). É isso que dá ao achado um alvo concreto
``arquivo:linha`` para delegar o refactor.
"""

import os
import traceback
from dataclasses import dataclass
from typing import Optional, Sequence

# Raiz do pacote telemetry_checker (…/telemetry_checker) — frames aqui são "nossos".
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Diretório da stdlib (…/Lib) — via um módulo built-in qualquer.
_STDLIB = os.path.dirname(os.path.abspath(os.__file__))


@dataclass(frozen=True)
class Frame:
    filename: str
    lineno: int
    function: str

    def __str__(self) -> str:
        return f"{self.filename}:{self.lineno} in {self.function}"


def _is_library(path: str) -> bool:
    p = os.path.abspath(path)
    if p.startswith(_PKG_ROOT):
        return True
    if "site-packages" in p or "dist-packages" in p:
        return True
    if p.startswith(_STDLIB):
        return True
    return False


def _is_app_frame(path: str, project_root: Optional[str]) -> bool:
    p = os.path.abspath(path)
    if project_root is not None:
        root = os.path.abspath(project_root)
        return p.startswith(root) and not p.startswith(_PKG_ROOT)
    return not _is_library(p)


def capture(
    project_root: Optional[str] = None,
    skip: Sequence[str] = (),
) -> Optional[Frame]:
    """Retorna o frame de app mais próximo, ou ``None`` se só houver frames de biblioteca."""
    stack = traceback.extract_stack()  # mais antigo → mais recente; o último é este capture()
    for summary in reversed(stack):
        if _is_app_frame(summary.filename, project_root):
            if any(s in summary.filename for s in skip):
                continue
            return Frame(summary.filename, summary.lineno, summary.name)
    return None
