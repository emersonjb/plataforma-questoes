"""Seleção de questões, comum a sessões abertas, de erros e simulados (SPEC §6.3.1)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CartaoRevisao,
    Edital,
    ExecucaoLista,
    ListaFixacao,
    ListaFixacaoQuestao,
    NoEdital,
    Questao,
    QuestaoNo,
    Tentativa,
)
from app.services import editais
from app.tempo import como_utc


@dataclass
class Selecao:
    itens: list[tuple[int, str]] = field(default_factory=list)  # (questao_id, motivo_selecao)
    pedida: int = 0
    de_complemento: int = 0

    @property
    def obtida(self) -> int:
        return len(self.itens)

    @property
    def ids(self) -> list[int]:
        return [q for q, _ in self.itens]


def reservadas_por_listas(edital_id: int) -> Select:
    """Questões de listas de fixação não arquivadas com execução pendente (SPEC §6.13.5, regra 0 de §6.3.1).
    Inclui tarefas ainda não publicadas: o aluno deve encontrar as questões pela primeira vez na lista."""
    return (
        select(ListaFixacaoQuestao.questao_id)
        .join(ListaFixacao, ListaFixacao.id == ListaFixacaoQuestao.lista_id)
        .join(ExecucaoLista, ExecucaoLista.lista_id == ListaFixacao.id)
        .where(
            ListaFixacao.edital_id == edital_id,
            ListaFixacao.arquivada.is_(False),
            ExecucaoLista.status.in_(("disponivel", "em_andamento")),
        )
    )


def candidatas(
    db: Session,
    edital: Edital,
    *,
    nos: list[int] | set[int] | None = None,
    tipos: list[str] | None = None,
    excluir_subarvores: list[int] | set[int] | None = None,
    todos_os_nos: list[NoEdital] | None = None,
) -> list[int]:
    """Ids das questões elegíveis: do edital, não anuladas, dos tipos permitidos e classificadas em
    algum tema não `excluido` dentro da seleção (`nos` inclui as subárvores; None = todo o edital,
    caso em que questões sem classificação também entram). `excluir_subarvores` recorta partes da
    seleção (usado pelas unidades residuais do simulado). Questões reservadas por listas de fixação
    pendentes nunca entram (regra 0)."""
    todos = todos_os_nos if todos_os_nos is not None else editais.nos_do_edital(db, edital.id)
    fora = editais.ids_efetivamente_excluidos(todos)
    q = select(Questao.id).where(
        Questao.edital_id == edital.id,
        Questao.anulada.is_(False),
        Questao.id.not_in(reservadas_por_listas(edital.id)),
    )
    if tipos:
        q = q.where(Questao.tipo.in_(tipos))
    if nos is None:
        permitidos = {n.id for n in todos} - fora
        sem_classificacao = Questao.id.not_in(select(QuestaoNo.questao_id))
        com_no_valido = Questao.id.in_(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(permitidos)))
        q = q.where(sem_classificacao | com_no_valido)
    else:
        permitidos = editais.ids_subarvore(todos, set(nos)) - fora
        if excluir_subarvores:
            permitidos -= editais.ids_subarvore(todos, set(excluir_subarvores))
        if not permitidos:
            return []
        q = q.where(Questao.id.in_(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(permitidos))))
    return list(db.scalars(q.order_by(Questao.id)))


def selecionar(
    db: Session,
    aluno_id: int,
    candidatas_ids: list[int],
    quantidade: int,
    *,
    ja_na_sessao: set[int] | None = None,
    cota_revisao: int = 0,
    momento: datetime,
    rng: random.Random | None = None,
    complementar: bool = True,
) -> Selecao:
    """Aplica as regras de §6.3.1 sobre o conjunto de candidatas.

    1. Nunca repete questões já presentes na sessão (`ja_na_sessao`).
    2. Questões com cartão ativo só entram quando vencidas (cota de revisão ou preenchimento normal).
    3. Preenchimento normal: primeiro, misturadas ao acaso, as não respondidas e as de cartão
       vencido; depois as sem cartão já respondidas, da tentativa mais antiga para a mais recente.
    4. Faltando questões, completa com cartões não vencidos (os que vencem antes primeiro) e registra
       quantas vieram desse complemento.
    """
    rng = rng or random.Random()
    resultado = Selecao(pedida=quantidade)
    disponiveis = [q for q in candidatas_ids if q not in (ja_na_sessao or set())]
    if quantidade <= 0 or not disponiveis:
        return resultado

    cartoes = dict(
        db.execute(
            select(CartaoRevisao.questao_id, CartaoRevisao.proxima_em).where(
                CartaoRevisao.aluno_id == aluno_id, CartaoRevisao.ativo.is_(True), CartaoRevisao.questao_id.in_(disponiveis)
            )
        ).all()
    )
    ultima_tentativa = dict(
        db.execute(
            select(Tentativa.questao_id, func.max(Tentativa.respondida_em))
            .where(Tentativa.aluno_id == aluno_id, Tentativa.questao_id.in_(disponiveis))
            .group_by(Tentativa.questao_id)
        ).all()
    )
    # SQLite devolve func.max(...) sem o tipo da coluna; normaliza para comparar.
    ultima_tentativa = {q: como_utc(_para_datetime(v)) for q, v in ultima_tentativa.items()}
    cartoes = {q: como_utc(v) for q, v in cartoes.items()}

    vencidas = sorted((q for q in disponiveis if q in cartoes and cartoes[q] <= momento), key=lambda q: (cartoes[q], q))
    nao_vencidas = sorted((q for q in disponiveis if q in cartoes and cartoes[q] > momento), key=lambda q: (cartoes[q], q))
    nao_respondidas = [q for q in disponiveis if q not in cartoes and q not in ultima_tentativa]
    respondidas = [q for q in disponiveis if q not in cartoes and q in ultima_tentativa]

    escolhidas: set[int] = set()

    def adicionar(questao_id: int, motivo: str) -> None:
        escolhidas.add(questao_id)
        resultado.itens.append((questao_id, motivo))

    # Cota de revisão: as mais atrasadas primeiro.
    for q in vencidas[: max(0, min(cota_revisao, quantidade))]:
        adicionar(q, "revisao_vencida")

    # Preenchimento normal, grupo 1: não respondidas + vencidas restantes, ao acaso.
    grupo1 = [(q, "nao_respondida") for q in nao_respondidas] + [
        (q, "revisao_vencida") for q in vencidas if q not in escolhidas
    ]
    rng.shuffle(grupo1)
    for q, motivo in grupo1:
        if resultado.obtida >= quantidade:
            break
        adicionar(q, motivo)

    # Grupo 2: respondidas sem cartão, da tentativa mais antiga para a mais recente (empate ao acaso).
    if resultado.obtida < quantidade:
        rng.shuffle(respondidas)
        respondidas.sort(key=lambda q: ultima_tentativa[q])
        for q in respondidas:
            if resultado.obtida >= quantidade:
                break
            adicionar(q, "mais_antiga")

    # Complemento: cartões ainda não vencidos.
    if complementar and resultado.obtida < quantidade:
        for q in nao_vencidas:
            if resultado.obtida >= quantidade:
                break
            adicionar(q, "complemento")
            resultado.de_complemento += 1
    return resultado


def _para_datetime(valor) -> datetime:
    if isinstance(valor, datetime):
        return valor
    return datetime.fromisoformat(str(valor))
