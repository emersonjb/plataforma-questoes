"""REST: contas, tokens e administração."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.api.comum import Admin, ContaAtual, Db, novo_router
from app.services import config_global, contas

router = novo_router()


class CadastroIn(BaseModel):
    papel: Literal["aluno", "professor"]
    login: str
    nome_exibicao: str
    senha: str | None = None
    codigo_convite: str | None = None


@router.post("/cadastro", status_code=201, tags=["Contas"], summary="Cadastro público de aluno ou professor")
def cadastro(dados: CadastroIn, db: Db) -> dict:
    conta, token = contas.cadastrar(db, **dados.model_dump())
    return {"conta": contas.conta_publica(conta), "token": token}


@router.get("/eu", tags=["Contas"])
def eu(conta: ContaAtual) -> dict:
    return contas.conta_publica(conta)


class SenhaIn(BaseModel):
    nova: str
    atual: str | None = None


@router.put("/eu/senha", status_code=204, tags=["Contas"])
def trocar_senha(dados: SenhaIn, conta: ContaAtual, db: Db) -> None:
    contas.definir_senha(db, conta, dados.nova, dados.atual)


@router.get("/tokens", tags=["Contas"])
def listar_tokens(conta: ContaAtual, db: Db) -> dict:
    return {"itens": [contas.token_publico(t) for t in contas.listar_tokens(db, conta)]}


class TokenIn(BaseModel):
    nome: str = Field(min_length=1, max_length=120)


@router.post("/tokens", status_code=201, tags=["Contas"], summary="Cria um token (valor exibido uma única vez)")
def criar_token(dados: TokenIn, conta: ContaAtual, db: Db) -> dict:
    registro, claro = contas.criar_token(db, conta, dados.nome)
    return {**contas.token_publico(registro), "token": claro}


@router.delete("/tokens/{token_id}", status_code=204, tags=["Contas"])
def revogar_token(token_id: int, conta: ContaAtual, db: Db) -> None:
    contas.revogar_token(db, conta, token_id)


# --------------------------------------------------------------------------- admin


@router.get("/admin/config", tags=["Admin"])
def ver_config(admin: Admin, db: Db) -> dict:
    return config_global.obter_todos(db)


@router.patch("/admin/config", tags=["Admin"])
def alterar_config(mudancas: dict[str, Any], admin: Admin, db: Db) -> dict:
    return config_global.alterar(db, admin, mudancas)


class ConviteIn(BaseModel):
    expira_em: datetime | None = None


@router.post("/admin/convites", status_code=201, tags=["Admin"])
def criar_convite(dados: ConviteIn, admin: Admin, db: Db) -> dict:
    convite, codigo = contas.criar_convite(db, admin, dados.expira_em)
    return {**contas.convite_publico(convite), "codigo": codigo}


@router.get("/admin/convites", tags=["Admin"])
def listar_convites(admin: Admin, db: Db) -> dict:
    return {"itens": [contas.convite_publico(c) for c in contas.listar_convites(db, admin)]}


@router.get("/admin/contas", tags=["Admin"])
def listar_contas(admin: Admin, db: Db, papel: str | None = None) -> dict:
    return {"itens": [contas.conta_publica(c) for c in contas.listar_contas(db, admin, papel)]}


class ContaPatch(BaseModel):
    ativa: bool | None = None
    nova_senha: str | None = None


@router.patch("/admin/contas/{conta_id}", tags=["Admin"])
def alterar_conta(conta_id: int, dados: ContaPatch, admin: Admin, db: Db) -> dict:
    conta = contas.alterar_conta(db, admin, conta_id, ativa=dados.ativa, nova_senha=dados.nova_senha)
    return contas.conta_publica(conta)
