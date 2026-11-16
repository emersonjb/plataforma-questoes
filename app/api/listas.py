"""REST: listas de fixação (SPEC §6.13, §8)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.api.comum import Aluno, ContaAtual, Db, Professor, novo_router
from app.services import listas, sessoes

router = novo_router()


class ListaIn(BaseModel):
    titulo: str
    descricao_md: str = ""
    questoes: list[int] = Field(description="Ids das questões do edital, na ordem em que o aluno vai resolvê-las")
    correcao_id: int | None = Field(None, description="Correção em elaboração: a lista vira tarefa dela (aparece na publicação)")


class ListaPatch(BaseModel):
    titulo: str | None = None
    descricao_md: str | None = None
    questoes: list[int] | None = Field(None, description="Substitui a lista inteira (só antes de o aluno começar)")
    arquivada: bool | None = None


def _com_avisos(db, conta, lista) -> dict[str, Any]:
    return {"lista": listas.lista_dict(db, conta, lista), "avisos": listas.avisos(db, lista)}


@router.get("/editais/{edital_id}/listas", tags=["Listas de fixação"], summary="Listas do edital (o aluno vê só as visíveis)")
def listar(edital_id: int, conta: ContaAtual, db: Db, arquivadas: bool = True) -> dict:
    return {"itens": [listas.lista_dict(db, conta, x) for x in listas.listar(db, conta, edital_id, arquivadas)]}


@router.post("/editais/{edital_id}/listas", status_code=201, tags=["Listas de fixação"], summary="Cria uma lista (livre ou tarefa)")
def criar(edital_id: int, dados: ListaIn, professor: Professor, db: Db) -> dict:
    lista = listas.criar(db, professor, edital_id, dados.titulo, dados.descricao_md, dados.questoes, dados.correcao_id)
    return _com_avisos(db, professor, lista)


@router.get("/listas/{lista_id}", tags=["Listas de fixação"], summary="Lista com questões, execuções e (professor) avisos")
def ver(lista_id: int, conta: ContaAtual, db: Db) -> dict:
    return listas.lista_dict(db, conta, listas.obter(db, conta, lista_id), detalhada=True)


@router.patch("/listas/{lista_id}", tags=["Listas de fixação"], summary="Edita título, descrição, questões ou arquivamento")
def editar(lista_id: int, dados: ListaPatch, professor: Professor, db: Db) -> dict:
    lista = listas.editar(
        db, professor, lista_id, titulo=dados.titulo, descricao_md=dados.descricao_md, questoes_ids=dados.questoes, arquivada=dados.arquivada
    )
    return _com_avisos(db, professor, lista)


@router.delete("/listas/{lista_id}", tags=["Listas de fixação"], summary="Exclui a lista (só antes de o aluno começar)")
def excluir(lista_id: int, professor: Professor, db: Db) -> dict:
    listas.excluir(db, professor, lista_id)
    return {"id": lista_id, "excluida": True}


@router.post("/listas/{lista_id}/reabrir", tags=["Listas de fixação"], summary="Libera uma nova execução (professor)")
def reabrir(lista_id: int, professor: Professor, db: Db) -> dict:
    execucao, dias = listas.reabrir(db, professor, lista_id)
    return {"execucao": listas.execucao_dict(db, execucao), "dias_desde_a_conclusao_anterior": dias}


@router.post("/listas/{lista_id}/iniciar", tags=["Listas de fixação"], summary="Cria ou retoma a sessão da execução pendente (aluno)")
def iniciar(lista_id: int, aluno: Aluno, db: Db) -> dict:
    return sessoes.sessao_dict(db, listas.iniciar(db, aluno, lista_id))
