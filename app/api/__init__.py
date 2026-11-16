"""API REST (/api/v1)."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.erros import ErroDominio


def criar_api() -> FastAPI:
    from app.api import chat, contas, correcao, editais, estudo, listas, questoes

    api = FastAPI(
        title="Plataforma de Estudos para Concursos",
        version="1",
        description="API REST. Autenticação: `Authorization: Bearer <token>`. "
        "Campos `*_md` trafegam Markdown/TeX bruto.",
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url=None,
    )
    for modulo in (contas, editais, questoes, estudo, correcao, chat, listas):
        api.include_router(modulo.router)

    @api.exception_handler(ErroDominio)
    async def _dominio(_: Request, e: ErroDominio):
        return JSONResponse({"erro": e.codigo, "mensagem": e.mensagem}, status_code=e.status)

    @api.exception_handler(RequestValidationError)
    async def _validacao(_: Request, e: RequestValidationError):
        partes = [f"{'.'.join(str(p) for p in err['loc'][1:]) or 'corpo'}: {err['msg']}" for err in e.errors()]
        return JSONResponse({"erro": "invalido", "mensagem": "; ".join(partes)}, status_code=422)

    @api.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException):
        codigos = {404: "nao_encontrado", 405: "metodo_nao_permitido", 401: "nao_autenticado", 403: "sem_permissao"}
        return JSONResponse(
            {"erro": codigos.get(e.status_code, "erro"), "mensagem": str(e.detail)}, status_code=e.status_code
        )

    return api
