"""Resumos do aluno e respostas às perguntas abertas dos resumos do professor (SPEC §6.7)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Ciclo, Conta, Correcao, NoEdital, PerguntaAberta, RespostaAberta, ResumoAluno, ResumoProfessor
from app.services import ciclos, permissoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora


def correcao_publicada(db: Session, correcao_id: int | None) -> bool:
    if correcao_id is None:
        return False
    c = db.get(Correcao, correcao_id)
    return c is not None and c.status == "publicada"


def _avaliacao_visivel(db: Session, conta: Conta, correcao_id: int | None) -> bool:
    """A correção em elaboração é invisível ao aluno: nota e feedback só aparecem após a publicação."""
    if correcao_id is None:
        return False
    return conta.papel == "professor" or correcao_publicada(db, correcao_id)


# --------------------------------------------------------------------------- resumos do aluno


def resumo_dict(db: Session, conta: Conta, r: ResumoAluno) -> dict[str, Any]:
    visivel = _avaliacao_visivel(db, conta, r.correcao_id)
    return {
        "id": r.id,
        "edital_id": r.edital_id,
        "no_id": r.no_id,
        "no_titulo": r.no.titulo if r.no else None,
        "titulo": r.titulo,
        "conteudo_md": r.conteudo_md,  # conteúdo escrito pelo aluno
        "enviado_em": r.enviado_em,
        "ciclo_id": r.ciclo_id,
        "nota": r.nota if visivel else None,
        "feedback_md": r.feedback_md if visivel else None,
        "corrigido": visivel and r.nota is not None,
        "editavel": r.correcao_id is None,
    }


def _texto(valor: Any, nome: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise Invalido(f"{nome} é obrigatório")
    return valor.strip()


def enviar(db: Session, aluno: Conta, edital_id: int, no_id: int, titulo: str, conteudo_md: str) -> ResumoAluno:
    """O resumo entra no ciclo em que foi enviado e é avaliado na correção desse ciclo."""
    edital = permissoes.obter_edital(db, aluno, edital_id)
    permissoes.exigir_dono(aluno, edital)
    no = db.get(NoEdital, no_id) if isinstance(no_id, int) else None
    if no is None or no.edital_id != edital.id:
        raise Invalido("Escolha um tema deste edital para o resumo")
    resumo = ResumoAluno(
        aluno_id=aluno.id,
        edital_id=edital.id,
        no_id=no.id,
        titulo=_texto(titulo, "Título")[:255],
        conteudo_md=_texto(conteudo_md, "Conteúdo"),
        enviado_em=agora(),
        ciclo_id=ciclos.ciclo_atual(db, edital).id,
    )
    db.add(resumo)
    db.flush()
    return resumo


def editar(db: Session, aluno: Conta, resumo_id: int, *, titulo: str | None = None, conteudo_md: str | None = None) -> ResumoAluno:
    """Sem versões: o texto é substituído. Editável até ser corrigido."""
    resumo = db.get(ResumoAluno, resumo_id)
    if resumo is None:
        raise NaoEncontrado("Resumo não encontrado")
    if aluno.papel != "aluno" or resumo.aluno_id != aluno.id:
        raise SemPermissao("Apenas o autor edita o resumo")
    if resumo.correcao_id is not None:
        raise Conflito("Este resumo já foi corrigido e não pode mais ser editado", "resumo_corrigido")
    if titulo is not None:
        resumo.titulo = _texto(titulo, "Título")[:255]
    if conteudo_md is not None:
        resumo.conteudo_md = _texto(conteudo_md, "Conteúdo")
    db.flush()
    return resumo


def obter(db: Session, conta: Conta, resumo_id: int) -> ResumoAluno:
    resumo = db.get(ResumoAluno, resumo_id)
    if resumo is None:
        raise NaoEncontrado("Resumo não encontrado")
    edital = permissoes.obter_edital(db, conta, resumo.edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    return resumo


def listar(db: Session, conta: Conta, edital_id: int | None = None) -> list[ResumoAluno]:
    """Aluno: os próprios (de um edital ou de todos). Professor: os do edital vinculado."""
    q = select(ResumoAluno).order_by(ResumoAluno.id.desc())
    if conta.papel == "aluno":
        q = q.where(ResumoAluno.aluno_id == conta.id)
        if edital_id is not None:
            q = q.where(ResumoAluno.edital_id == edital_id)
    else:
        if edital_id is None:
            raise Invalido("Informe o edital")
        edital = permissoes.obter_edital(db, conta, edital_id)
        permissoes.exigir_professor_vinculado(conta, edital)
        q = q.where(ResumoAluno.edital_id == edital.id)
    return list(db.scalars(q))


# --------------------------------------------------------------------------- perguntas abertas


def _pergunta_publicada(db: Session, pergunta_id: int) -> tuple[PerguntaAberta, ResumoProfessor]:
    pergunta = db.get(PerguntaAberta, pergunta_id)
    if pergunta is None or pergunta.resumo.correcao.status != "publicada":
        raise NaoEncontrado("Pergunta não encontrada")
    return pergunta, pergunta.resumo


def resposta_editavel(db: Session, resposta: RespostaAberta) -> bool:
    """Editável só até o fim do ciclo em que foi enviada."""
    ciclo = db.get(Ciclo, resposta.ciclo_id) if resposta.ciclo_id else None
    return ciclo is not None and resposta.correcao_id is None and agora() < ciclo.fim


def responder_pergunta(db: Session, aluno: Conta, pergunta_id: int, conteudo_md: str) -> RespostaAberta:
    """Uma única resposta por pergunta. Entra no ciclo do envio e é avaliada na correção desse ciclo."""
    pergunta, resumo = _pergunta_publicada(db, pergunta_id)
    edital = permissoes.obter_edital(db, aluno, resumo.edital_id)
    permissoes.exigir_dono(aluno, edital)
    conteudo_md = _texto(conteudo_md, "Resposta")
    # Consulta direta: a relação `pergunta.resposta` pode estar em cache de antes da criação.
    existente = db.scalar(select(RespostaAberta).where(RespostaAberta.pergunta_id == pergunta.id))
    if existente is not None:
        ciclos.materializar(db, edital)
        if not resposta_editavel(db, existente):
            raise Conflito("O ciclo em que você respondeu já terminou; a resposta não pode mais ser alterada", "resposta_fechada")
        existente.conteudo_md = conteudo_md
        db.flush()
        return existente
    resposta = RespostaAberta(
        pergunta=pergunta,
        aluno_id=aluno.id,
        conteudo_md=conteudo_md,
        respondida_em=agora(),
        ciclo_id=ciclos.ciclo_atual(db, edital).id,
    )
    db.add(resposta)
    db.flush()
    return resposta


def resposta_dict(db: Session, conta: Conta, r: RespostaAberta) -> dict[str, Any]:
    visivel = _avaliacao_visivel(db, conta, r.correcao_id)
    return {
        "id": r.id,
        "pergunta_id": r.pergunta_id,
        "conteudo_md": r.conteudo_md,  # conteúdo escrito pelo aluno
        "respondida_em": r.respondida_em,
        "ciclo_id": r.ciclo_id,
        "nota": r.nota if visivel else None,
        "feedback_md": r.feedback_md if visivel else None,
        "editavel": resposta_editavel(db, r),
    }


def resumo_professor_dict(db: Session, conta: Conta, rp: ResumoProfessor) -> dict[str, Any]:
    return {
        "id": rp.id,
        "correcao_id": rp.correcao_id,
        "edital_id": rp.edital_id,
        "no_id": rp.no_id,
        "no_titulo": rp.no.titulo if rp.no else None,
        "titulo": rp.titulo,
        "conteudo_md": rp.conteudo_md,
        "perguntas": [
            {
                "id": p.id,
                "enunciado_md": p.enunciado_md,
                "resposta": resposta_dict(db, conta, p.resposta) if p.resposta else None,
            }
            for p in rp.perguntas
        ],
    }


def resumos_do_professor(db: Session, conta: Conta, edital_id: int | None = None) -> list[ResumoProfessor]:
    """Resumos do professor já publicados, para o aluno ler e responder (ou para o professor consultar)."""
    q = (
        select(ResumoProfessor)
        .join(Correcao, Correcao.id == ResumoProfessor.correcao_id)
        .where(Correcao.status == "publicada")
        .order_by(ResumoProfessor.id.desc())
    )
    from app.db.models import Edital

    q = q.join(Edital, Edital.id == ResumoProfessor.edital_id)
    q = q.where(Edital.aluno_id == conta.id) if conta.papel == "aluno" else q.where(Edital.professor_id == conta.id)
    if edital_id is not None:
        q = q.where(ResumoProfessor.edital_id == edital_id)
    return list(db.scalars(q))


def perguntas_sem_resposta(db: Session, aluno: Conta, edital_id: int | None = None) -> list[PerguntaAberta]:
    return [p for rp in resumos_do_professor(db, aluno, edital_id) for p in rp.perguntas if p.resposta is None]
