"""Dependências e utilidades da API REST."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.models import Conta
from app.http import RotaTransacional, get_db
from app.services import contas
from app.services.erros import NaoAutenticado, SemPermissao


def novo_router(**kw) -> APIRouter:
    return APIRouter(route_class=RotaTransacional, **kw)


def token_do_cabecalho(request: Request) -> str:
    cabecalho = request.headers.get("authorization", "")
    esquema, _, token = cabecalho.partition(" ")
    if esquema.lower() != "bearer" or not token.strip():
        raise NaoAutenticado("Envie o cabeçalho Authorization: Bearer <token>")
    return token.strip()


def conta_atual(request: Request, db: Annotated[Session, Depends(get_db)]) -> Conta:
    return contas.autenticar_token(db, token_do_cabecalho(request))


def exigir_papel(*papeis: str):
    def dep(conta: Annotated[Conta, Depends(conta_atual)]) -> Conta:
        if conta.papel not in papeis:
            raise SemPermissao(f"Ação restrita a: {', '.join(papeis)}")
        return conta

    return dep


Db = Annotated[Session, Depends(get_db)]
ContaAtual = Annotated[Conta, Depends(conta_atual)]
Aluno = Annotated[Conta, Depends(exigir_papel("aluno"))]
Professor = Annotated[Conta, Depends(exigir_papel("professor"))]
Admin = Annotated[Conta, Depends(exigir_papel("admin"))]
