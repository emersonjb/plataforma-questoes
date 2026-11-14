"""Recursos: contestação do aluno sobre uma questão, respondida pelo professor (SPEC §6.6)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conta, Edital, Questao, Recurso, Sessao, Tentativa
from app.services import permissoes, questoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora

DECISOES = ("deferido_gabarito", "deferido_anulacao", "indeferido")


def recurso_dict(r: Recurso, db: Session | None = None) -> dict[str, Any]:
    d = {
        "id": r.id,
        "status": r.status,
        "aluno_id": r.aluno_id,
        "questao_id": r.questao_id,
        "edital_id": r.questao.edital_id,
        "tentativa_id": r.tentativa_id,
        "sessao_id": r.sessao_id,
        "texto_md": r.texto_md,  # conteúdo escrito pelo aluno
        "resposta_md": r.resposta_md,
        "professor_id": r.professor_id,
        "criado_em": r.criado_em,
        "respondido_em": r.respondido_em,
    }
    if db is not None:
        d["questao"] = questoes.questao_dict(r.questao, True, db)
        if r.tentativa is not None:
            d["resposta_do_aluno"] = r.tentativa.resposta
    return d


def abrir(db: Session, aluno: Conta, questao_id: int, texto_md: str, sessao_id: int | None = None) -> Recurso:
    """O aluno só contesta questões cujo gabarito já viu: respondidas em sessão aberta/de erros,
    ou de um simulado já enviado."""
    if aluno.papel != "aluno":
        raise SemPermissao("Apenas alunos abrem recursos")
    if not texto_md or not texto_md.strip():
        raise Invalido("Escreva o motivo do recurso")
    questao = db.get(Questao, questao_id)
    if questao is None:
        raise NaoEncontrado("Questão não encontrada")
    q = select(Tentativa).where(Tentativa.aluno_id == aluno.id, Tentativa.questao_id == questao_id)
    if sessao_id is not None:
        q = q.where(Tentativa.sessao_id == sessao_id)
    tentativa = db.scalar(q.order_by(Tentativa.respondida_em.desc(), Tentativa.id.desc()).limit(1))
    if tentativa is None:
        sessao = db.get(Sessao, sessao_id) if sessao_id is not None else None
        if sessao is not None and sessao.aluno_id == aluno.id and sessao.tipo == "simulado" and sessao.status == "em_andamento":
            raise Conflito("No simulado, os recursos só podem ser abertos após o envio final", "simulado_em_andamento")
        raise SemPermissao("Você só pode abrir recurso sobre questões que já respondeu")
    pendente = db.scalar(
        select(Recurso.id).where(Recurso.aluno_id == aluno.id, Recurso.questao_id == questao_id, Recurso.status == "pendente")
    )
    if pendente is not None:
        raise Conflito("Você já tem um recurso pendente sobre esta questão", "recurso_duplicado")
    recurso = Recurso(
        aluno_id=aluno.id, questao_id=questao_id, tentativa_id=tentativa.id, sessao_id=tentativa.sessao_id, texto_md=texto_md.strip()
    )
    db.add(recurso)
    db.flush()
    return recurso


def listar(
    db: Session, conta: Conta, *, edital_id: int | None = None, status: str | None = None, questao_id: int | None = None
) -> list[Recurso]:
    """Aluno: os próprios. Professor: os dos editais a que está vinculado."""
    q = select(Recurso).join(Questao, Questao.id == Recurso.questao_id).order_by(Recurso.id.desc())
    if conta.papel == "aluno":
        q = q.where(Recurso.aluno_id == conta.id)
    elif conta.papel == "professor":
        q = q.join(Edital, Edital.id == Questao.edital_id).where(Edital.professor_id == conta.id)
    else:
        raise SemPermissao("Recursos são de alunos e professores")
    if edital_id is not None:
        q = q.where(Questao.edital_id == edital_id)
    if status:
        q = q.where(Recurso.status == status)
    if questao_id is not None:
        q = q.where(Recurso.questao_id == questao_id)
    return list(db.scalars(q))


def obter(db: Session, conta: Conta, recurso_id: int) -> Recurso:
    recurso = db.get(Recurso, recurso_id)
    if recurso is None:
        raise NaoEncontrado("Recurso não encontrado")
    if conta.papel == "aluno" and recurso.aluno_id == conta.id:
        return recurso
    if permissoes.eh_professor_vinculado(conta, recurso.questao.edital):
        return recurso
    raise SemPermissao("Recurso de outro aluno ou edital")


def responder(
    db: Session,
    professor: Conta,
    recurso_id: int,
    decisao: str,
    resposta_md: str,
    *,
    novo_gabarito: str | None = None,
) -> Recurso:
    """`deferido_gabarito` altera o gabarito; `deferido_anulacao` anula; ambos disparam o recálculo."""
    recurso = db.get(Recurso, recurso_id)
    if recurso is None:
        raise NaoEncontrado("Recurso não encontrado")
    permissoes.exigir_professor_vinculado(professor, recurso.questao.edital)
    if recurso.status != "pendente":
        raise Conflito("Este recurso já foi respondido", "recurso_ja_respondido")
    if decisao not in DECISOES:
        raise Invalido(f"decisao deve ser uma de: {', '.join(DECISOES)}")
    if not resposta_md or not resposta_md.strip():
        raise Invalido("A resposta ao recurso precisa de texto")
    if decisao == "deferido_gabarito":
        if not novo_gabarito:
            raise Invalido("Informe o novo gabarito ao deferir a alteração")
        questoes.alterar_gabarito(db, professor, recurso.questao_id, novo_gabarito, resposta_md, recurso_id=recurso.id)
    elif decisao == "deferido_anulacao":
        questoes.anular(db, professor, recurso.questao_id, resposta_md, recurso_id=recurso.id)
    recurso.status = decisao
    recurso.resposta_md = resposta_md.strip()
    recurso.professor_id = professor.id
    recurso.respondido_em = agora()
    db.flush()
    return recurso
