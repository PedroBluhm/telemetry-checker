"""Middlewares de runtime: contam queries por request e expõem ``X-Query-Count``."""


class QueryBudgetExceeded(Exception):
    """Levantada por um middleware em modo ``raise`` quando o gate reprova o request."""


__all__ = ["QueryBudgetExceeded"]
