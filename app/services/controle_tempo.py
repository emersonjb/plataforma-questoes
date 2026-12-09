"""Controle de tempo (SPEC §6.14): tempo-alvo, medidas válidas, mediana, ritmo do simulado e
acerto relâmpago. As estatísticas de tempo por tema ficam em `estatisticas`, junto das demais."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Edital, Questao, Tentativa
from app.services.erros import Invalido

TIPOS_OBJETIVOS = ("multipla_escolha", "certo_errado")  # discursivas ficam fora das medidas agregadas


def parametros() -> dict[str, Any]:
    """Valores padrão do controle de tempo, num lugar só (SPEC, nota ao agente de código)."""
    return {
        "tempo_min_valido_s": 1,
        "tempo_max_valido_s": 15 * 60,  # acima disso, aba esquecida (§6.14.2)
        "relampago_teto_s": 15,
        "relampago_fracao": 1 / 3,
        "ritmo_tolerancia_s": 60,  # "no ritmo" entre −1 e +1 min (§6.14.3)
    }


def alvo_derivado(regras: dict[str, Any] | None) -> int | None:
    """Duração do simulado ÷ total de questões, arredondado ao segundo (§6.14.1)."""
    regras = regras or {}
    duracao, total = regras.get("duracao_min"), regras.get("total_questoes")
    if not duracao or not total:
        return None
    return round(duracao * 60 / total)


def alvo_efetivo(edital: Edital) -> int | None:
    if edital.tempo_alvo_s:
        return edital.tempo_alvo_s
    from app.services.editais import normalizar_regras_simulado  # editais usa este módulo

    try:
        return alvo_derivado(normalizar_regras_simulado(edital.regras_simulado))
    except Invalido:  # regras inválidas gravadas por versões antigas: sem alvo, sem quebrar a página
        return None


def valido(segundos: int | None) -> bool:
    p = parametros()
    return segundos is not None and p["tempo_min_valido_s"] <= segundos <= p["tempo_max_valido_s"]


def mediana(valores: list[int] | list[float]) -> float | None:
    if not valores:
        return None
    v = sorted(valores)
    meio = len(v) // 2
    return float(v[meio]) if len(v) % 2 else (v[meio - 1] + v[meio]) / 2


def ritmo_s(respondidas: int, alvo_s: int | None, decorrido_s: int) -> int | None:
    """Folga do simulado: positivo = adiantado, negativo = atrasado (§6.14.3)."""
    if not alvo_s:
        return None
    return respondidas * alvo_s - decorrido_s


def texto_ritmo(folga_s: int | None) -> str:
    if folga_s is None:
        return ""
    if abs(folga_s) <= parametros()["ritmo_tolerancia_s"]:
        return "no ritmo"
    minutos = abs(folga_s) // 60
    return f"{minutos} min {'adiantado' if folga_s > 0 else 'atrasado'}"


def resumo_de_tentativas(tentativas: list[Tentativa], alvo_s: int | None) -> dict[str, Any]:
    """Mediana e quantas passaram do alvo, entre as medidas válidas de questões objetivas
    (resultado do simulado, §6.14.3)."""
    tempos = [
        t.tempo_gasto_s for t in tentativas
        if t.questao.tipo in TIPOS_OBJETIVOS and t.resultado != "anulada" and valido(t.tempo_gasto_s)
    ]  # fmt: skip
    return {
        "medidas": len(tempos),
        "mediana_s": mediana(tempos),
        "acima_do_alvo": sum(1 for x in tempos if x > alvo_s) if alvo_s else None,
    }


def alvo_da_questao(tipo: str, alvo_s: int | None) -> int | None:
    """Discursivas não têm alvo: o tempo delas aparece só na própria tentativa (§6.14.1)."""
    return alvo_s if tipo in TIPOS_OBJETIVOS else None


# --------------------------------------------------------------------------- acerto relâmpago (§6.14.6)


def eh_relampago(resultado: str, duvidosa: bool, tipo: str, tempo_s: int | None, referencia_s: int | None) -> bool:
    """Para uma tentativa que não é a primeira da questão: acerto convicto, objetiva, tempo válido de
    até `relampago_teto_s` e até `relampago_fracao` da referência."""
    p = parametros()
    if resultado != "acerto" or duvidosa or tipo not in TIPOS_OBJETIVOS or not valido(tempo_s) or not referencia_s:
        return False
    return tempo_s <= p["relampago_teto_s"] and tempo_s <= p["relampago_fracao"] * referencia_s


def marcas_de_repeticao(db: Session, aluno_id: int, edital: Edital, questao_ids: set[int] | list[int]) -> dict[int, dict[str, Any]]:
    """Por tentativa do aluno nessas questões: `tentativas_anteriores` (quantas vezes já tinha
    respondido a questão) e `acerto_relampago`. A referência do relâmpago é o tempo da primeira
    tentativa da questão ou, se ela não tem medida válida, o tempo-alvo."""
    if not questao_ids:
        return {}
    alvo = alvo_efetivo(edital)
    por_questao: dict[int, list[Any]] = defaultdict(list)
    for linha in db.execute(
        select(Tentativa.id, Tentativa.questao_id, Tentativa.resultado, Tentativa.duvidosa, Tentativa.tempo_gasto_s, Questao.tipo)
        .join(Questao, Questao.id == Tentativa.questao_id)
        .where(Tentativa.aluno_id == aluno_id, Tentativa.questao_id.in_(list(questao_ids)))
        .order_by(Tentativa.respondida_em, Tentativa.id)
    ):
        por_questao[linha.questao_id].append(linha)
    marcas: dict[int, dict[str, Any]] = {}
    for linhas in por_questao.values():
        primeira = linhas[0].tempo_gasto_s
        referencia = primeira if valido(primeira) else alvo
        for k, t in enumerate(linhas):
            marcas[t.id] = {
                "tentativas_anteriores": k,
                "acerto_relampago": k > 0 and eh_relampago(t.resultado, t.duvidosa, t.tipo, t.tempo_gasto_s, referencia),
            }
    return marcas
