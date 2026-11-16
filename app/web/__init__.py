"""Interface web (Jinja2 + HTMX)."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.erros import ErroDominio, NaoAutenticado
from app.web.comum import RAIZ, Redirecionar, render


def _redirecionar(request: Request, url: str) -> Response:
    if request.headers.get("hx-request") == "true":
        return Response(status_code=204, headers={"HX-Redirect": url})
    return RedirectResponse(url, status_code=303)


def _render_erro(request: Request, status: int, titulo: str, mensagem: str) -> Response:
    """Página de erro. A sessão da rota já foi fechada; usa uma nova só para o layout."""
    from app.db.models import Conta
    from app.db.sessao import nova_sessao

    db = nova_sessao()
    try:
        request.state.db = db
        conta_id = getattr(request.state, "conta_id", None)
        request.state.conta = db.get(Conta, conta_id) if conta_id else None
        return render(request, "erro.html", status, titulo_erro=titulo, mensagem=mensagem)
    finally:
        db.close()


def montar_web(app: FastAPI) -> None:
    from app.web import chat, contas, correcao, editais, estudo, inicio, listas, questoes

    app.mount("/static", StaticFiles(directory=str(RAIZ / "static")), name="static")
    for modulo in (inicio, contas, editais, questoes, estudo, correcao, chat, listas):
        app.include_router(modulo.router)

    @app.exception_handler(Redirecionar)
    async def _redir(request: Request, e: Redirecionar):
        return _redirecionar(request, e.url)

    @app.exception_handler(ErroDominio)
    async def _dominio(request: Request, e: ErroDominio):
        if isinstance(e, NaoAutenticado):
            return _redirecionar(request, "/entrar")
        if request.headers.get("hx-request") == "true":
            return Response(
                f'<div class="alerta erro" role="alert">{_escapar(e.mensagem)}</div>',
                status_code=e.status,
                media_type="text/html",
            )
        titulos = {403: "Sem permissão", 404: "Não encontrado", 409: "Conflito"}
        return _render_erro(request, e.status, titulos.get(e.status, "Não foi possível concluir"), e.mensagem)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, e: StarletteHTTPException):
        if e.status_code == 404:
            return _render_erro(request, 404, "Não encontrado", "Página não encontrada.")
        return _render_erro(request, e.status_code, "Erro", str(e.detail))


def _escapar(texto: str) -> str:
    from markupsafe import escape

    return str(escape(texto))
