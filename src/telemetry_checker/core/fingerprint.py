"""Normalização de SQL em *fingerprint* estável, para agrupar queries do mesmo shape.

Normalizador leve baseado em regex (padrão). O ponto delicado é lexing (strings vs
comentários); para SQL gerado por ORM — o caso comum — a heurística abaixo basta. Para
robustez total (comentários dentro de strings etc.), instale o extra ``[sqlparse]``.
"""

import hashlib
import re

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_STRING = re.compile(r"'(?:[^']|'')*'")
_PYFORMAT_NAMED = re.compile(r"%\(\w+\)s")
_PYFORMAT = re.compile(r"%[sdfi]")
_NAMED_PARAM = re.compile(r"(?<!:):\w+")  # :id, mas não o :: de casts do Postgres
_NUMBERED_PARAM = re.compile(r"\$\d+")  # $1, $2 ...
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")  # inteiros/floats isolados, não dentro de ident.
_IN_LIST = re.compile(r"\bin\s*\(\s*\?(?:\s*,\s*\?)*\s*\)")
_WS = re.compile(r"\s+")


def normalize(sql: str) -> str:
    """Reduz um SQL ao seu *shape* canônico (literais → ``?``, minúsculo, sem comentários)."""
    sql = _BLOCK_COMMENT.sub(" ", sql)
    sql = _LINE_COMMENT.sub(" ", sql)
    sql = _STRING.sub("?", sql)
    sql = _PYFORMAT_NAMED.sub("?", sql)
    sql = _PYFORMAT.sub("?", sql)
    sql = _NAMED_PARAM.sub("?", sql)
    sql = _NUMBERED_PARAM.sub("?", sql)
    sql = _NUMBER.sub("?", sql)
    sql = sql.lower()
    sql = _IN_LIST.sub("in (?)", sql)
    return _WS.sub(" ", sql).strip()


def fingerprint(sql: str) -> str:
    """Hash curto e estável do shape normalizado — chave de agrupamento para N+1."""
    return hashlib.sha1(normalize(sql).encode("utf-8")).hexdigest()[:16]
