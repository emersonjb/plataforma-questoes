"""Repetição espaçada com FSRS (SPEC §6.5). Parâmetros do agendador num único lugar."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fsrs import Card, Rating, Scheduler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CartaoRevisao, Edital, Questao, QuestaoNo, Tentativa
from app.services import config_global
from app.tempo import agora


def criar_agendador(db: Session) -> Scheduler:
    """Agendador da instância.

    - Sem passos de (re)aprendizado em minutos: uma questão errada volta em dias, não na mesma sessão.
    - Sem `fuzzing`: reconstruir um cartão a partir das tentativas dá sempre o mesmo resultado.
    """
    return Scheduler(
        desired_retention=float(config_global.obter(db, "fsrs_retencao_desejada")),
        learning_steps=(),
        relearning_steps=(),
        enable_fuzzing=False,
    )


def nota_fsrs(resultado: str, duvidosa: bool) -> Rating | None:
    """erro/branco → Again; acerto duvidoso → Hard; acerto → Good; `Easy` não é usado."""
    if resultado in ("erro", "branco"):
        return Rating.Again
    if resultado == "acerto":
        return Rating.Hard if duvidosa else Rating.Good
    return None  # pendente ou anulada não avaliam o cartão


def reconstruir_cartao(db: Session, aluno_id: int, questao: Questao, agendador: Scheduler | None = None) -> CartaoRevisao | None:
    """Recria o cartão reproduzindo as tentativas em ordem. É o único caminho de escrita do cartão,
    usado tanto a cada nova tentativa quanto no recálculo após mudança de gabarito/anulação.

    O cartão nasce na primeira tentativa com erro (ou branco), já avaliada como `Again`; acertos
    anteriores são ignorados. Sem erro restante, ou com a questão anulada, o cartão é desativado.
    """
    cartao = db.scalar(
        select(CartaoRevisao).where(CartaoRevisao.aluno_id == aluno_id, CartaoRevisao.questao_id == questao.id)
    )
    tentativas = (
        []
        if questao.anulada
        else list(
            db.scalars(
                select(Tentativa)
                .where(Tentativa.aluno_id == aluno_id, Tentativa.questao_id == questao.id)
                .order_by(Tentativa.respondida_em, Tentativa.id)
            )
        )
    )
    avaliacoes: list[tuple[Rating, datetime]] = []
    for t in tentativas:
        nota = nota_fsrs(t.resultado, t.duvidosa)
        if nota is None or (not avaliacoes and nota is not Rating.Again):
            continue
        avaliacoes.append((nota, t.respondida_em))
    if not avaliacoes:
        if cartao is not None:
            cartao.ativo = False
        return cartao

    agendador = agendador or criar_agendador(db)
    card = Card(card_id=questao.id, due=avaliacoes[0][1])
    for nota, momento in avaliacoes:
        card, _ = agendador.review_card(card, nota, review_datetime=momento)
    if cartao is None:
        cartao = CartaoRevisao(aluno_id=aluno_id, questao_id=questao.id, estado_fsrs=card.to_dict(), proxima_em=card.due)
        db.add(cartao)
    else:
        cartao.estado_fsrs, cartao.proxima_em = card.to_dict(), card.due
    cartao.ativo = True
    db.flush()
    return cartao


def cartoes_do_edital(db: Session, aluno_id: int, edital_id: int, nos: set[int] | None = None) -> list[CartaoRevisao]:
    q = (
        select(CartaoRevisao)
        .join(Questao, Questao.id == CartaoRevisao.questao_id)
        .where(
            CartaoRevisao.aluno_id == aluno_id,
            CartaoRevisao.ativo.is_(True),
            Questao.edital_id == edital_id,
            Questao.anulada.is_(False),
        )
        .order_by(CartaoRevisao.proxima_em, CartaoRevisao.id)
    )
    if nos is not None:
        q = q.where(Questao.id.in_(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(nos))))
    return list(db.scalars(q))


def fila(db: Session, aluno_id: int, edital: Edital) -> dict[str, Any]:
    """Resumo da fila de revisão do edital: vencidas agora e nos próximos 7 dias."""
    momento = agora()
    cartoes = cartoes_do_edital(db, aluno_id, edital.id)
    return {
        "total": len(cartoes),
        "vencidas": sum(1 for c in cartoes if c.proxima_em <= momento),
        "proximos_7_dias": sum(1 for c in cartoes if momento < c.proxima_em <= momento + timedelta(days=7)),
        "proxima_em": min((c.proxima_em for c in cartoes), default=None),
    }
