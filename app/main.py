"""Cria o app: /api/v1 (REST), /mcp (MCP) e / (web), todos sobre a mesma camada de serviços."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from app.api import criar_api
from app.config import get_settings
from app.db.sessao import aplicar_migracoes, transacao
from app.mcp.servidor import AppMCP
from app.services import contas
from app.web import montar_web


def inicializar_banco() -> None:
    cfg = get_settings()
    aplicar_migracoes()
    with transacao() as db:
        contas.garantir_admin_inicial(db, cfg.admin_login, cfg.admin_senha)


def criar_app(inicializar: bool = True) -> FastAPI:
    """`inicializar=False` (testes) pula migrações e admin inicial, mas mantém o ciclo de vida do MCP."""
    mcp = AppMCP()

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        if inicializar:
            inicializar_banco()
        async with mcp.gerenciador.run():
            yield

    app = FastAPI(title="Concursos", lifespan=ciclo_de_vida, openapi_url=None, docs_url=None, redoc_url=None)
    app.mount("/api/v1", criar_api())
    app.router.routes.append(Route("/mcp", endpoint=mcp))
    montar_web(app)
    return app


app = criar_app()


def executar() -> None:
    import uvicorn

    cfg = get_settings()
    uvicorn.run("app.main:app", host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    executar()
