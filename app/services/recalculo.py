"""Recálculo após alteração de gabarito ou anulação (SPEC §6.2). Serviço único e transacional."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Edital, Questao, Sessao, SessaoQuestao, Tentativa
from app.services import revisao


def recalcular_questao(db: Session, questao: Questao) -> dict[str, int]:
    """1. resultado de todas as tentativas da questão; 2. resultado dos simulados que a contêm;
    3. cartões FSRS reconstruídos a partir das tentativas. Estatísticas são derivadas (sem cache)."""
    from app.services.sessoes import calcular_resultado, nota_efetiva

    limiar = questao.edital.limiar_acerto_discursiva
    tentativas = list(db.scalars(select(Tentativa).where(Tentativa.questao_id == questao.id)))
    for t in tentativas:
        t.resultado = calcular_resultado(questao, t.resposta, nota_efetiva(db, t), limiar)
    db.flush()

    simulados = list(
        db.scalars(
            select(Sessao)
            .join(SessaoQuestao, SessaoQuestao.sessao_id == Sessao.id)
            .where(SessaoQuestao.questao_id == questao.id, Sessao.tipo == "simulado", Sessao.status != "em_andamento")
        )
    )
    if simulados:
        from app.services import simulado

        for sessao in simulados:
            simulado.recalcular_resultado(db, sessao)

    alunos = {t.aluno_id for t in tentativas}
    agendador = revisao.criar_agendador(db) if alunos else None
    for aluno_id in alunos:
        revisao.reconstruir_cartao(db, aluno_id, questao, agendador)

    if questao.anulada:
        # Lista de fixação em andamento cuja única pendência era esta questão: conclui agora (§6.13.3).
        from app.services import listas

        for sessao in db.scalars(
            select(Sessao)
            .join(SessaoQuestao, SessaoQuestao.sessao_id == Sessao.id)
            .where(SessaoQuestao.questao_id == questao.id, Sessao.tipo == "fixacao", Sessao.status == "em_andamento")
        ):
            listas.apos_resposta(db, sessao)
    db.flush()
    return {"tentativas": len(tentativas), "simulados": len(simulados), "cartoes": len(alunos)}


def recalcular_tudo(db: Session) -> dict[str, int]:
    """CLI `recalcular`: refaz resultados, simulados e cartões a partir das tentativas."""
    from app.db.models import CartaoRevisao
    from app.services import simulado
    from app.services.sessoes import calcular_resultado, nota_efetiva

    total = {"tentativas": 0, "simulados": 0, "cartoes": 0}
    limiares = dict(db.execute(select(Edital.id, Edital.limiar_acerto_discursiva)).all())
    pares: set[tuple[int, int]] = set()
    for t in db.scalars(select(Tentativa)):
        q = t.questao
        t.resultado = calcular_resultado(q, t.resposta, nota_efetiva(db, t), limiares[q.edital_id])
        pares.add((t.aluno_id, q.id))
        total["tentativas"] += 1
    db.flush()
    for sessao in db.scalars(select(Sessao).where(Sessao.tipo == "simulado", Sessao.status != "em_andamento")):
        simulado.recalcular_resultado(db, sessao)
        total["simulados"] += 1
    agendador = revisao.criar_agendador(db)
    pares |= set(db.execute(select(CartaoRevisao.aluno_id, CartaoRevisao.questao_id)).all())
    for aluno_id, questao_id in pares:
        revisao.reconstruir_cartao(db, aluno_id, db.get(Questao, questao_id), agendador)
        total["cartoes"] += 1
    db.flush()
    return total
