"""Paginação por cursor (id crescente ou decrescente)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import Select
from sqlalchemy.orm import Session

from app.services.erros import Invalido

LIMITE_PADRAO = 50
LIMITE_MAX = 200


def paginar(
    db: Session, consulta: Select, coluna_id: Any, cursor: str | None, limite: int | None, decrescente: bool = False
) -> tuple[list[Any], str | None]:
    """Devolve (itens, proximo_cursor). O cursor é opaco para o cliente."""
    limite = max(1, min(limite or LIMITE_PADRAO, LIMITE_MAX))
    if cursor:
        try:
            ultimo = int(cursor)
        except ValueError as e:
            raise Invalido("Cursor inválido") from e
        consulta = consulta.where(coluna_id < ultimo if decrescente else coluna_id > ultimo)
    consulta = consulta.order_by(coluna_id.desc() if decrescente else coluna_id.asc()).limit(limite + 1)
    itens = list(db.scalars(consulta).unique())
    proximo = None
    if len(itens) > limite:
        itens = itens[:limite]
        proximo = str(itens[-1].id)
    return itens, proximo
