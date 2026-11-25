"""Estatísticas por edital (SPEC §6.11). Sempre derivadas das tentativas, sem cache persistente."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Ciclo,
    Conta,
    Correcao,
    Edital,
    PerguntaAberta,
    Questao,
    QuestaoNo,
    RespostaAberta,
    ResumoAluno,
    ResumoProfessor,
    Tentativa,
)
from app.services import config_global, editais, permissoes, revisao, simulado
from app.tempo import agora, data_local, inicio_do_dia

CATEGORIAS = ("erro_convicto", "erro_duvidoso", "acerto_duvidoso", "acerto_convicto")


def categoria(resultado: str, duvidosa: bool) -> str | None:
    """Matriz de confiança (§6.9). Branco conta como erro; anuladas e pendentes ficam de fora."""
    if resultado in ("erro", "branco"):
        return "erro_duvidoso" if duvidosa else "erro_convicto"
    if resultado == "acerto":
        return "acerto_duvidoso" if duvidosa else "acerto_convicto"
    return None


COLUNAS_MATRIZ = ("tema", "respondidas", *CATEGORIAS)
PERIODOS_EM_DIAS = (7, 30, 90)
TENTATIVAS = ("novas", "revisao")  # filtro de tentativas (§6.11.4); "" = todas


def normalizar_tentativas(valor: str | None) -> str:
    """"novas", "revisao" ou "" (todas, inclusive para valor desconhecido)."""
    return valor if valor in TENTATIVAS else ""


def _data(texto: str | None) -> date | None:
    try:
        return date.fromisoformat(texto) if texto else None
    except ValueError:
        return None


def resolver_periodo(db: Session, edital: Edital, periodo: str = "", de: str = "", ate: str = "") -> dict[str, Any]:
    """Filtro de período da página (§6.11.1) → {"periodo", "inicio", "fim", "de", "ate", "ciclo"}.

    `periodo`: "" (tudo), "7"/"30"/"90" (dias até agora), "personalizado" (datas `de` e `ate`,
    ISO, a final incluída, no fuso global; datas invertidas são trocadas) ou "ciclo:<número>"
    (o intervalo [início, fim) do ciclo). Valor desconhecido ou ciclo inexistente vale "tudo"."""
    tudo = {"periodo": "", "inicio": None, "fim": None, "de": None, "ate": None, "ciclo": None}
    if periodo.isdigit() and int(periodo) in PERIODOS_EM_DIAS:
        return {**tudo, "periodo": periodo, "inicio": agora() - timedelta(days=int(periodo))}
    if periodo == "personalizado":
        d_de, d_ate = _data(de), _data(ate)
        if d_de and d_ate and d_de > d_ate:
            d_de, d_ate = d_ate, d_de
        fuso = config_global.fuso(db)
        return {
            **tudo,
            "periodo": periodo,
            "de": d_de,
            "ate": d_ate,
            "inicio": inicio_do_dia(d_de, fuso) if d_de else None,
            "fim": inicio_do_dia(d_ate + timedelta(days=1), fuso) if d_ate else None,
        }
    if periodo.startswith("ciclo:") and periodo[6:].isdigit():
        ciclo = db.scalar(select(Ciclo).where(Ciclo.edital_id == edital.id, Ciclo.numero == int(periodo[6:])))
        if ciclo is not None:
            return {**tudo, "periodo": periodo, "inicio": ciclo.inicio, "fim": ciclo.fim, "ciclo": ciclo}
    return tudo


def percentual(n: dict[str, Any], categoria_: str) -> float:
    """Fração (0–1) das respondidas do nó que caíram na categoria; 0 sem respostas (§6.11.3)."""
    return n[categoria_] / n["respondidas"] if n["respondidas"] else 0.0


def ordenar_nos(
    nos: list[dict[str, Any]], coluna: str = "tema", decrescente: bool = False, percentuais: bool = False
) -> list[dict[str, Any]]:
    """Cópia da árvore de desempenho com os irmãos de cada nível ordenados por `coluna` (§6.11.3).
    "tema" é a ordem do edital; empates mantêm a ordem do edital. Com `percentuais`, as categorias
    são comparadas pelo percentual exato sobre as respondidas do nó (Respondidas segue em quantidade)."""
    if coluna not in COLUNAS_MATRIZ:
        coluna = "tema"
    if coluna == "tema":
        ordenados = list(reversed(nos)) if decrescente else list(nos)
    else:
        chave = (lambda n: percentual(n, coluna)) if percentuais and coluna in CATEGORIAS else (lambda n: n[coluna])
        ordenados = sorted(nos, key=chave, reverse=decrescente)  # `sorted` é estável, inclusive com reverse
    return [{**n, "filhos": ordenar_nos(n["filhos"], coluna, decrescente, percentuais)} for n in ordenados]


def _vazio() -> dict[str, Any]:
    return {"respondidas": 0, "acertos": 0, **{c: 0 for c in CATEGORIAS}}


def _somar(alvo: dict[str, Any], cat: str) -> None:
    alvo["respondidas"] += 1
    alvo[cat] += 1
    if cat.startswith("acerto"):
        alvo["acertos"] += 1


def _com_taxa(d: dict[str, Any]) -> dict[str, Any]:
    d["taxa_acerto"] = round(d["acertos"] / d["respondidas"], 4) if d["respondidas"] else None
    return d


def _primeiras_tentativas(aluno_id: int, edital_id: int):
    """Ids da primeira tentativa do aluno em cada questão do edital, em todo o histórico
    (menor `respondida_em`, desempate pelo id), independentemente do período (§6.11.4)."""
    ordem = func.row_number().over(partition_by=Tentativa.questao_id, order_by=(Tentativa.respondida_em, Tentativa.id))
    numeradas = (
        select(Tentativa.id.label("id"), ordem.label("n"))
        .join(Questao, Questao.id == Tentativa.questao_id)
        .where(Tentativa.aluno_id == aluno_id, Questao.edital_id == edital_id)
        .subquery()
    )
    return select(numeradas.c.id).where(numeradas.c.n == 1)


def _tentativas(
    db: Session, aluno_id: int, edital_id: int, inicio: datetime | None, fim: datetime | None, tentativas: str = ""
):
    q = (
        select(Tentativa.id, Tentativa.questao_id, Tentativa.resultado, Tentativa.duvidosa, Tentativa.respondida_em, Tentativa.ciclo_id)
        .join(Questao, Questao.id == Tentativa.questao_id)
        .where(Tentativa.aluno_id == aluno_id, Questao.edital_id == edital_id)
        .order_by(Tentativa.respondida_em, Tentativa.id)
    )
    if inicio is not None:
        q = q.where(Tentativa.respondida_em >= inicio)
    if fim is not None:
        q = q.where(Tentativa.respondida_em < fim)
    if tentativas == "novas":
        q = q.where(Tentativa.id.in_(_primeiras_tentativas(aluno_id, edital_id)))
    elif tentativas == "revisao":
        q = q.where(Tentativa.id.not_in(_primeiras_tentativas(aluno_id, edital_id)))
    return db.execute(q).all()


def taxas_por_no(
    db: Session,
    aluno_id: int,
    edital: Edital,
    inicio: datetime | None = None,
    fim: datetime | None = None,
    tentativas: str = "",
) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    """(total, por nó). Cada nó agrega a sua subárvore; uma tentativa conta uma vez por nó,
    mesmo que a questão esteja classificada em vários descendentes dele."""
    nos = editais.nos_do_edital(db, edital.id)
    pai = {n.id: n.pai_id for n in nos}
    nos_da_questao: dict[int, set[int]] = defaultdict(set)
    for qid, nid in db.execute(
        select(QuestaoNo.questao_id, QuestaoNo.no_id).join(Questao, Questao.id == QuestaoNo.questao_id).where(Questao.edital_id == edital.id)
    ):
        nos_da_questao[qid].add(nid)
    ancestrais: dict[int, set[int]] = {}
    for qid, diretos in nos_da_questao.items():
        todos: set[int] = set()
        for nid in diretos:
            atual: int | None = nid
            while atual is not None and atual not in todos:
                todos.add(atual)
                atual = pai.get(atual)
        ancestrais[qid] = todos

    total = _vazio()
    por_no: dict[int, dict[str, Any]] = {n.id: _vazio() for n in nos}
    for _, qid, resultado, duvidosa, _, _ in _tentativas(db, aluno_id, edital.id, inicio, fim, tentativas):
        cat = categoria(resultado, duvidosa)
        if cat is None:
            continue
        _somar(total, cat)
        for nid in ancestrais.get(qid, ()):
            _somar(por_no[nid], cat)
    return _com_taxa(total), {nid: _com_taxa(d) for nid, d in por_no.items()}


def arvore_de_desempenho(db: Session, aluno_id: int, edital: Edital, inicio=None, fim=None, tentativas: str = "") -> dict[str, Any]:
    total, por_no = taxas_por_no(db, aluno_id, edital, inicio, fim, tentativas)
    filhos = editais.mapa_filhos(editais.nos_do_edital(db, edital.id))

    def montar(pai_id: int | None) -> list[dict[str, Any]]:
        return [
            {"id": n.id, "codigo": n.codigo, "titulo": n.titulo, "excluido": n.excluido, **por_no[n.id], "filhos": montar(n.id)}
            for n in filhos.get(pai_id, [])
        ]

    return {"total": total, "nos": montar(None)}


def evolucao_por_ciclo(db: Session, aluno_id: int, edital: Edital, inicio=None, fim=None, tentativas: str = "") -> list[dict[str, Any]]:
    ciclos_ = {c.id: c for c in db.scalars(select(Ciclo).where(Ciclo.edital_id == edital.id))}
    por_ciclo: dict[int, dict[str, Any]] = defaultdict(_vazio)
    for _, _, resultado, duvidosa, _, ciclo_id in _tentativas(db, aluno_id, edital.id, inicio, fim, tentativas):
        cat = categoria(resultado, duvidosa)
        if cat is not None and ciclo_id in ciclos_:
            _somar(por_ciclo[ciclo_id], cat)
    return [
        {"ciclo_id": c.id, "numero": c.numero, "inicio": c.inicio, "fim": c.fim, "status": c.status, **_com_taxa(por_ciclo[c.id])}
        for c in sorted(ciclos_.values(), key=lambda c: c.numero)
        if c.id in por_ciclo
    ]


def volume_por_dia(db: Session, aluno_id: int, edital: Edital, inicio=None, fim=None, tentativas: str = "") -> list[dict[str, Any]]:
    fuso = config_global.fuso(db)
    dias: dict[Any, dict[str, int]] = defaultdict(lambda: {"questoes": 0, "acertos": 0})
    for _, _, resultado, _, respondida_em, _ in _tentativas(db, aluno_id, edital.id, inicio, fim, tentativas):
        dia = dias[data_local(respondida_em, fuso)]
        dia["questoes"] += 1
        dia["acertos"] += resultado == "acerto"
    return [{"dia": d.isoformat(), **v} for d, v in sorted(dias.items())]


def notas(db: Session, aluno_id: int, edital: Edital, inicio=None, fim=None, apenas_publicadas: bool = True) -> dict[str, list]:
    """Notas de resumos e de perguntas abertas ao longo do tempo."""

    def visivel(correcao_id: int | None) -> bool:
        if correcao_id is None:
            return False
        if not apenas_publicadas:
            return True
        c = db.get(Correcao, correcao_id)
        return c is not None and c.status == "publicada"

    def no_periodo(momento: datetime) -> bool:
        return (inicio is None or momento >= inicio) and (fim is None or momento < fim)

    resumos = [
        {"id": r.id, "titulo": r.titulo, "no_id": r.no_id, "enviado_em": r.enviado_em, "nota": r.nota}
        for r in db.scalars(
            select(ResumoAluno).where(ResumoAluno.aluno_id == aluno_id, ResumoAluno.edital_id == edital.id).order_by(ResumoAluno.enviado_em)
        )
        if r.nota is not None and visivel(r.correcao_id) and no_periodo(r.enviado_em)
    ]
    respostas = [
        {"id": r.id, "pergunta_id": r.pergunta_id, "respondida_em": r.respondida_em, "nota": r.nota}
        for r in db.scalars(
            select(RespostaAberta)
            .join(PerguntaAberta, PerguntaAberta.id == RespostaAberta.pergunta_id)
            .join(ResumoProfessor, ResumoProfessor.id == PerguntaAberta.resumo_professor_id)
            .where(RespostaAberta.aluno_id == aluno_id, ResumoProfessor.edital_id == edital.id)
            .order_by(RespostaAberta.respondida_em)
        )
        if r.nota is not None and visivel(r.correcao_id) and no_periodo(r.respondida_em)
    ]
    return {"resumos": resumos, "respostas_abertas": respostas}


def do_edital(
    db: Session,
    conta: Conta,
    edital_id: int,
    inicio: datetime | None = None,
    fim: datetime | None = None,
    tentativas: str = "",
) -> dict[str, Any]:
    """Conjunto completo. Acesso: o aluno dono e o professor vinculado.

    `tentativas` ("novas", "revisao" ou "" = todas, §6.11.4) filtra as seções feitas de tentativas
    avulsas; a fila de revisão, os simulados e as notas não mudam com ele."""
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    aluno_id = edital.aluno_id
    from app.services import ciclos

    ciclos.materializar(db, edital)
    tentativas = normalizar_tentativas(tentativas)
    return {
        "edital_id": edital.id,
        "periodo": {"inicio": inicio, "fim": fim},
        "tentativas": tentativas or "todas",
        "desempenho": arvore_de_desempenho(db, aluno_id, edital, inicio, fim, tentativas),
        "evolucao_por_ciclo": evolucao_por_ciclo(db, aluno_id, edital, inicio, fim, tentativas),
        "volume_por_dia": volume_por_dia(db, aluno_id, edital, inicio, fim, tentativas),
        "fila_revisao": revisao.fila(db, aluno_id, edital),
        "simulados": [
            s for s in simulado.historico(db, aluno_id, edital)
            if (inicio is None or s["encerrada_em"] >= inicio) and (fim is None or s["encerrada_em"] < fim)
        ],
        "notas": notas(db, aluno_id, edital, inicio, fim, apenas_publicadas=conta.papel == "aluno"),
    }
