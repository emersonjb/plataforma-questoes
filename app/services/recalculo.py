"""Recálculo após alteração de gabarito ou anulação (SPEC §6.2). Preenchido nas fases 3 e 4."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Questao


def recalcular_questao(db: Session, questao: Questao) -> None:
    return None
