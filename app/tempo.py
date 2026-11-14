"""Relógio central. Tudo é guardado em UTC; o fuso global só define limites de dia/ciclo."""
from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

_congelado: datetime | None = None


def agora() -> datetime:
    """Instante atual em UTC (com tzinfo). Testes podem congelar com `congelar`."""
    return _congelado or datetime.now(UTC)


def congelar(instante: datetime | None) -> None:
    global _congelado
    _congelado = instante


def como_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def data_local(dt: datetime, fuso: str) -> date:
    return como_utc(dt).astimezone(ZoneInfo(fuso)).date()


def inicio_do_dia(d: date, fuso: str) -> datetime:
    """Meia-noite local do dia `d`, em UTC."""
    return datetime.combine(d, time.min, tzinfo=ZoneInfo(fuso)).astimezone(UTC)


def meia_noite_apos(dt: datetime, dias: int, fuso: str) -> datetime:
    """Meia-noite local do dia (data local de `dt` + `dias`), em UTC."""
    return inicio_do_dia(data_local(dt, fuso) + timedelta(days=dias), fuso)
