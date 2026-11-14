"""Pedidos de ajuda: vinculam um professor a um edital (SPEC §4.4)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import Ciclo, Conta, Correcao, PedidoAjuda
from app.services import permissoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora


def pedido_dict(p: PedidoAjuda) -> dict[str, Any]:
    return {
        "id": p.id,
        "status": p.status,
        "mensagem": p.mensagem,
        "aluno": {"id": p.aluno_id, "nome_exibicao": p.aluno.nome_exibicao, "login": p.aluno.login},
        "professor": {"id": p.professor_id, "nome_exibicao": p.professor.nome_exibicao, "login": p.professor.login},
        "edital": {"id": p.edital_id, "titulo": p.edital.titulo},
        "criado_em": p.criado_em,
        "respondido_em": p.respondido_em,
    }


def criar(
    db: Session,
    aluno: Conta,
    edital_id: int,
    *,
    professor_id: int | None = None,
    professor_login: str | None = None,
    mensagem: str | None = None,
) -> PedidoAjuda:
    edital = permissoes.obter_edital(db, aluno, edital_id)
    permissoes.exigir_dono(aluno, edital)
    if professor_id is not None:
        professor = db.get(Conta, professor_id)
    elif professor_login:
        professor = db.scalar(select(Conta).where(Conta.login == professor_login.strip().lower()))
    else:
        raise Invalido("Informe o professor (id ou login)")
    if professor is None or professor.papel != "professor" or not professor.ativa:
        raise NaoEncontrado("Professor não encontrado")
    if edital.professor_id == professor.id:
        raise Conflito("Esse professor já está vinculado ao edital", "ja_vinculado")
    pendente = db.scalar(
        select(PedidoAjuda).where(
            PedidoAjuda.edital_id == edital.id, PedidoAjuda.professor_id == professor.id, PedidoAjuda.status == "pendente"
        )
    )
    if pendente is not None:
        raise Conflito("Já existe um pedido pendente para esse professor neste edital", "pedido_duplicado")
    pedido = PedidoAjuda(aluno_id=aluno.id, professor_id=professor.id, edital_id=edital.id, mensagem=(mensagem or "").strip())
    db.add(pedido)
    db.flush()
    return pedido


def listar(db: Session, conta: Conta, status: str | None = None) -> list[PedidoAjuda]:
    q = select(PedidoAjuda).order_by(PedidoAjuda.id.desc())
    if conta.papel == "aluno":
        q = q.where(PedidoAjuda.aluno_id == conta.id)
    elif conta.papel == "professor":
        q = q.where(PedidoAjuda.professor_id == conta.id)
    else:
        raise SemPermissao("Pedidos de ajuda são de alunos e professores")
    if status:
        q = q.where(PedidoAjuda.status == status)
    return list(db.scalars(q))


def _pendente(db: Session, pedido_id: int) -> PedidoAjuda:
    pedido = db.get(PedidoAjuda, pedido_id)
    if pedido is None:
        raise NaoEncontrado("Pedido não encontrado")
    return pedido


def _exigir_pendente(pedido: PedidoAjuda) -> None:
    if pedido.status != "pendente":
        raise Conflito(f"O pedido já está {pedido.status}", "pedido_ja_respondido")


def aceitar(db: Session, professor: Conta, pedido_id: int) -> PedidoAjuda:
    """O aceite substitui o vínculo: o professor anterior perde o acesso imediatamente.
    O novo herda a correção em elaboração e os ciclos ainda pendentes."""
    pedido = _pendente(db, pedido_id)
    if professor.papel != "professor" or pedido.professor_id != professor.id:
        raise SemPermissao("Apenas o professor destinatário responde ao pedido")
    _exigir_pendente(pedido)
    momento = agora()
    pedido.status, pedido.respondido_em = "aceito", momento
    pedido.edital.professor_id = professor.id
    db.execute(
        update(PedidoAjuda)
        .where(PedidoAjuda.edital_id == pedido.edital_id, PedidoAjuda.status == "pendente", PedidoAjuda.id != pedido.id)
        .values(status="cancelado", respondido_em=momento)
    )
    db.execute(
        update(Correcao)
        .where(
            Correcao.status == "em_elaboracao",
            Correcao.ciclo_id.in_(select(Ciclo.id).where(Ciclo.edital_id == pedido.edital_id)),
        )
        .values(professor_id=professor.id)
    )
    db.flush()
    return pedido


def recusar(db: Session, professor: Conta, pedido_id: int) -> PedidoAjuda:
    pedido = _pendente(db, pedido_id)
    if professor.papel != "professor" or pedido.professor_id != professor.id:
        raise SemPermissao("Apenas o professor destinatário responde ao pedido")
    _exigir_pendente(pedido)
    pedido.status, pedido.respondido_em = "recusado", agora()
    db.flush()
    return pedido


def cancelar(db: Session, aluno: Conta, pedido_id: int) -> PedidoAjuda:
    pedido = _pendente(db, pedido_id)
    if aluno.papel != "aluno" or pedido.aluno_id != aluno.id:
        raise SemPermissao("Apenas o aluno que fez o pedido pode cancelá-lo")
    _exigir_pendente(pedido)
    pedido.status, pedido.respondido_em = "cancelado", agora()
    db.flush()
    return pedido
