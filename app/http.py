"""Infraestrutura HTTP comum às fachadas REST e web."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Request
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.db.sessao import nova_sessao


class RotaTransacional(APIRoute):
    """Uma sessão de banco por requisição: commit se o handler retorna, rollback se levanta.

    O commit acontece antes de a resposta ser enviada, de modo que o cliente nunca
    recebe sucesso de uma escrita que falhou.
    """

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request):
            db = nova_sessao()
            request.state.db = db
            try:
                resposta = await original(request)
                db.commit()
                return resposta
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

        return handler


def get_db(request: Request) -> Session:
    return request.state.db
