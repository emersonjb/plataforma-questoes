"""Construtores de dados para os testes."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Conta, Edital, Questao
from app.services import editais, pedidos, questoes

ARVORE = [
    {
        "codigo": "1",
        "titulo": "Direito Constitucional",
        "qtd_questoes_prova": 6,
        "filhos": [
            {"codigo": "1.1", "titulo": "Direitos fundamentais"},
            {"codigo": "1.2", "titulo": "Organização do Estado"},
        ],
    },
    {"codigo": "2", "titulo": "Direito Administrativo", "qtd_questoes_prova": 4},
    {"codigo": "3", "titulo": "Informática", "qtd_questoes_prova": 2, "excluido": True},
]


def novo_edital(db: Session, aluno: Conta, **extra: Any) -> Edital:
    dados = {"titulo": "Analista Judiciário", "banca": "Cebraspe", "orgao": "TRT", "ano": 2026, "arvore": ARVORE}
    dados.update(extra)
    edital = editais.criar(db, aluno, dados)
    db.commit()
    return edital


def vincular(db: Session, aluno: Conta, professor: Conta, edital: Edital) -> None:
    pedido = pedidos.criar(db, aluno, edital.id, professor_id=professor.id)
    pedidos.aceitar(db, professor, pedido.id)
    db.commit()


def nos_por_codigo(db: Session, edital: Edital) -> dict[str, int]:
    return {n.codigo: n.id for n in editais.nos_do_edital(db, edital.id)}


def ce(no_id: int, enunciado: str = "Assertiva.", gabarito: str = "C", **extra: Any) -> dict[str, Any]:
    return {
        "tipo": "certo_errado",
        "enunciado_md": enunciado,
        "gabarito": gabarito,
        "origem": "professor",
        "nos": [no_id],
        **extra,
    }


def me(no_id: int, enunciado: str = "Qual?", gabarito: str = "B", **extra: Any) -> dict[str, Any]:
    return {
        "tipo": "multipla_escolha",
        "enunciado_md": enunciado,
        "alternativas": [{"letra": letra, "texto_md": f"Opção {letra}"} for letra in "ABCD"],
        "gabarito": gabarito,
        "origem": "prova_anterior",
        "origem_banca": "FCC",
        "origem_ano": 2024,
        "nos": [no_id],
        **extra,
    }


def discursiva(no_id: int, enunciado: str = "Discorra.", **extra: Any) -> dict[str, Any]:
    return {
        "tipo": "discursiva",
        "enunciado_md": enunciado,
        "padrao_resposta_md": "Espera-se que...",
        "origem": "professor",
        "nos": [no_id],
        **extra,
    }


def criar_questoes(db: Session, professor: Conta, edital: Edital, itens: list[dict[str, Any]]) -> list[Questao]:
    criadas = questoes.criar_lote(db, professor, edital.id, itens)
    db.commit()
    return criadas


def cenario(db: Session, nova_conta) -> dict[str, Any]:
    """Aluno com edital, professor vinculado e os ids dos temas por código."""
    aluno, token_aluno = nova_conta("aluno")
    professor, token_prof = nova_conta("professor")
    edital = novo_edital(db, aluno)
    vincular(db, aluno, professor, edital)
    return {
        "aluno": aluno,
        "token_aluno": token_aluno,
        "professor": professor,
        "token_prof": token_prof,
        "edital": edital,
        "nos": nos_por_codigo(db, edital),
    }
