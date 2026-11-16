"""Parâmetros globais (config_global). Padrões num único lugar."""
from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.db.models import ConfigGlobal, Conta
from app.services.erros import Invalido, SemPermissao

PADROES: dict[str, Any] = {
    "cadastro_aberto": True,
    "variacao_simulado_pct": 15,
    "fsrs_retencao_desejada": 0.9,
    "fuso_horario": "America/Sao_Paulo",
    "material_max_mb": 20,
}

DESCRICOES: dict[str, str] = {
    "cadastro_aberto": "Cadastro aberto (sem convite)",
    "variacao_simulado_pct": "Variação aleatória das quotas do simulado (%)",
    "fsrs_retencao_desejada": "Retenção desejada do FSRS (0,70 a 0,99)",
    "fuso_horario": "Fuso horário (nome IANA)",
    "material_max_mb": "Tamanho máximo de cada material enviado pelo professor (MB)",
}


def _validar(chave: str, valor: Any) -> Any:
    if chave not in PADROES:
        raise Invalido(f"Parâmetro desconhecido: {chave}")
    if chave == "cadastro_aberto":
        if not isinstance(valor, bool):
            raise Invalido("cadastro_aberto deve ser verdadeiro ou falso")
    elif chave == "variacao_simulado_pct":
        if isinstance(valor, bool) or not isinstance(valor, int) or not 0 <= valor <= 100:
            raise Invalido("variacao_simulado_pct deve ser inteiro entre 0 e 100")
    elif chave == "fsrs_retencao_desejada":
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0.7 <= valor <= 0.99:
            raise Invalido("fsrs_retencao_desejada deve estar entre 0.7 e 0.99")
        valor = float(valor)
    elif chave == "material_max_mb":
        if isinstance(valor, bool) or not isinstance(valor, int) or not 1 <= valor <= 1024:
            raise Invalido("material_max_mb deve ser inteiro entre 1 e 1024")
    elif chave == "fuso_horario":
        try:
            ZoneInfo(str(valor))
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise Invalido(f"Fuso horário inválido: {valor}") from e
    return valor


def obter(db: Session, chave: str) -> Any:
    linha = db.get(ConfigGlobal, chave)
    return linha.valor if linha is not None else PADROES[chave]


def obter_todos(db: Session) -> dict[str, Any]:
    valores = dict(PADROES)
    for linha in db.query(ConfigGlobal).all():
        if linha.chave in valores:
            valores[linha.chave] = linha.valor
    return valores


def fuso(db: Session) -> str:
    return obter(db, "fuso_horario")


def alterar(db: Session, ator: Conta, mudancas: dict[str, Any]) -> dict[str, Any]:
    if ator.papel != "admin":
        raise SemPermissao("Apenas o administrador altera parâmetros globais")
    for chave, valor in mudancas.items():
        valor = _validar(chave, valor)
        linha = db.get(ConfigGlobal, chave)
        if linha is None:
            db.add(ConfigGlobal(chave=chave, valor=valor))
        else:
            linha.valor = valor
    db.flush()
    return obter_todos(db)
