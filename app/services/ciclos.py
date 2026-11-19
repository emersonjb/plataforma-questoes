"""Ciclos: períodos fixos por edital, materializados sob demanda (SPEC §6.8)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import Ciclo, Edital, Questao, Recurso, RespostaAberta, ResumoAluno, Tentativa
from app.services import config_global
from app.tempo import agora, meia_noite_apos


def ciclo_dict(c: Ciclo) -> dict[str, Any]:
    return {"id": c.id, "edital_id": c.edital_id, "numero": c.numero, "inicio": c.inicio, "fim": c.fim, "status": c.status}


def _teve_atividade(db: Session, ciclo: Ciclo) -> bool:
    """Tentativas, resumos do aluno, respostas abertas ou recursos abertos no período."""
    if db.scalar(select(exists().where(Tentativa.ciclo_id == ciclo.id))):
        return True
    if db.scalar(select(exists().where(ResumoAluno.ciclo_id == ciclo.id))):
        return True
    if db.scalar(select(exists().where(RespostaAberta.ciclo_id == ciclo.id))):
        return True
    return bool(
        db.scalar(
            select(
                exists().where(
                    Recurso.questao_id == Questao.id,
                    Questao.edital_id == ciclo.edital_id,
                    Recurso.criado_em >= ciclo.inicio,
                    Recurso.criado_em < ciclo.fim,
                )
            )
        )
    )


def _garantir(db: Session, edital: Edital, numero: int, inicio: datetime, fuso) -> Ciclo:
    """Cria o ciclo `numero` se ele ainda não existir e o devolve.

    Duas requisições simultâneas podem materializar o mesmo ciclo (ex.: `status` do aluno e `pendencias`
    do professor logo depois da virada). Um INSERT comum faria a segunda falhar na restrição única
    (edital_id, numero); com ON CONFLICT DO NOTHING ela aguarda a trava de escrita e reaproveita o ciclo
    que a primeira criou.
    """
    db.flush()
    db.execute(
        sqlite_insert(Ciclo.__table__)
        .values(
            edital_id=edital.id,
            numero=numero,
            inicio=inicio,
            fim=meia_noite_apos(inicio, edital.ciclo_intervalo_dias, fuso),
            status="aberto",
        )
        .on_conflict_do_nothing(index_elements=["edital_id", "numero"])
    )
    return db.scalars(select(Ciclo).where(Ciclo.edital_id == edital.id, Ciclo.numero == numero)).one()


def materializar(db: Session, edital: Edital, momento: datetime | None = None) -> Ciclo:
    """Cria os ciclos que faltam até `momento`, fecha os terminados e devolve o ciclo aberto.

    O primeiro ciclo começa na criação do edital. Cada ciclo termina à meia-noite local
    (fuso global) do dia `inicio + ciclo_intervalo_dias`; o seguinte começa onde o anterior
    terminou. Como o fim é fixado na criação, mudar o intervalo só afeta o próximo ciclo.
    """
    from app.services import simulado  # import tardio: simulado depende de ciclos

    simulado.expirar_vencidos(db, edital_id=edital.id)  # a atividade deles conta antes de fechar ciclos
    momento = momento or agora()
    fuso = config_global.fuso(db)
    ultimo = db.scalar(select(Ciclo).where(Ciclo.edital_id == edital.id).order_by(Ciclo.numero.desc()).limit(1))
    if ultimo is None:
        ultimo = _garantir(db, edital, 1, edital.criado_em, fuso)
    while ultimo.fim <= momento:
        if ultimo.status == "aberto":
            ultimo.status = "aguardando_correcao" if _teve_atividade(db, ultimo) else "sem_atividade"
        ultimo = _garantir(db, edital, ultimo.numero + 1, ultimo.fim, fuso)
    return ultimo


def ciclo_atual(db: Session, edital: Edital) -> Ciclo:
    return materializar(db, edital)


def ciclo_para(db: Session, edital: Edital, momento: datetime) -> Ciclo:
    """Ciclo ao qual pertence uma atividade ocorrida em `momento` (ex.: simulado encerrado por prazo
    e só consolidado depois). Se o ciclo daquele instante já foi corrigido, a atividade vai para o atual."""
    atual = materializar(db, edital)
    if momento >= atual.inicio:
        return atual
    ciclo = db.scalar(select(Ciclo).where(Ciclo.edital_id == edital.id, Ciclo.inicio <= momento, Ciclo.fim > momento))
    if ciclo is None or ciclo.status == "corrigido" or (ciclo.correcao is not None and ciclo.correcao.status == "publicada"):
        return atual
    if ciclo.status == "sem_atividade":
        ciclo.status = "aguardando_correcao"
    return ciclo


def listar(db: Session, edital: Edital) -> list[Ciclo]:
    materializar(db, edital)
    return list(db.scalars(select(Ciclo).where(Ciclo.edital_id == edital.id).order_by(Ciclo.numero)))
