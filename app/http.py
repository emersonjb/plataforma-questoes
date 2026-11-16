"""Infraestrutura HTTP comum às fachadas REST e web."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse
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


def download_seguro(caminho: Path, nome_arquivo: str) -> FileResponse:
    """Arquivo enviado por usuário: sempre baixado, nunca exibido no navegador (SPEC §6.12.5).

    `attachment` + `application/octet-stream` + `nosniff` impedem que um HTML, SVG etc. execute
    código no contexto do site. O nome vai codificado conforme RFC 6266 quando não é ASCII.
    """
    return FileResponse(
        caminho,
        media_type="application/octet-stream",
        filename=nome_arquivo,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
