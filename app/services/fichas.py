"""Fichas: percepções dos professores sobre o aluno (SPEC §6.10). Texto livre, reescrito por inteiro."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Conta, FichaEdital, FichaGeral
from app.services import permissoes
from app.services.erros import Conflito, Invalido, NaoEncontrado
from app.tempo import agora


def _dict(ficha: FichaGeral | FichaEdital | None, **chave: int) -> dict[str, Any]:
    return {
        **chave,
        "conteudo_md": ficha.conteudo_md if ficha else "",
        "versao": ficha.versao if ficha else 0,
        "atualizada_em": ficha.atualizada_em if ficha else None,
        "atualizada_por": ficha.atualizada_por if ficha else None,
    }


def _gravar(db: Session, ficha, conta: Conta, conteudo_md: str, versao: int) -> None:
    """Concorrência otimista: a escrita envia a versão lida; se a ficha mudou, 409."""
    if not isinstance(conteudo_md, str):
        raise Invalido("conteudo_md deve ser texto")
    if isinstance(versao, bool) or not isinstance(versao, int):
        raise Invalido("Informe a versão lida da ficha")
    if ficha.versao != versao:
        raise Conflito(
            f"A ficha foi alterada por outra pessoa (versão atual: {ficha.versao}). Leia de novo antes de escrever.",
            "conflito_de_versao",
        )
    ficha.conteudo_md = conteudo_md
    ficha.versao = versao + 1
    ficha.atualizada_em = agora()
    ficha.atualizada_por = conta.id
    db.flush()


def ler_geral(db: Session, conta: Conta, aluno_id: int) -> dict[str, Any]:
    aluno = db.get(Conta, aluno_id)
    if aluno is None or aluno.papel != "aluno":
        raise NaoEncontrado("Aluno não encontrado")
    permissoes.exigir_acesso_ficha_geral(db, conta, aluno_id)
    return _dict(db.get(FichaGeral, aluno_id), aluno_id=aluno_id)


def escrever_geral(db: Session, conta: Conta, aluno_id: int, conteudo_md: str, versao: int) -> dict[str, Any]:
    """Editável pelo próprio aluno e por qualquer professor vinculado a algum edital dele."""
    ler_geral(db, conta, aluno_id)
    ficha = db.get(FichaGeral, aluno_id)
    if ficha is None:
        ficha = FichaGeral(aluno_id=aluno_id, conteudo_md="", versao=0)
        db.add(ficha)
        db.flush()
    _gravar(db, ficha, conta, conteudo_md, versao)
    return _dict(ficha, aluno_id=aluno_id)


def ler_edital(db: Session, conta: Conta, edital_id: int) -> dict[str, Any]:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    return _dict(db.get(FichaEdital, edital_id), edital_id=edital_id)


def escrever_edital(db: Session, conta: Conta, edital_id: int, conteudo_md: str, versao: int) -> dict[str, Any]:
    """Só o professor vinculado escreve; o aluno apenas lê."""
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_professor_vinculado(conta, edital)
    ficha = db.get(FichaEdital, edital_id)
    if ficha is None:
        ficha = FichaEdital(edital_id=edital_id, conteudo_md="", versao=0)
        db.add(ficha)
        db.flush()
    _gravar(db, ficha, conta, conteudo_md, versao)
    return _dict(ficha, edital_id=edital_id)
