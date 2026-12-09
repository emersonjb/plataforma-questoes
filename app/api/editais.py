"""REST: editais, árvore de temas e pedidos de ajuda."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.api.comum import Aluno, ContaAtual, Db, Professor, novo_router
from app.services import editais, pedidos

router = novo_router()


class NoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int | None = Field(None, description="Só em PUT /arvore: mantém o tema existente")
    codigo: str | None = None
    titulo: str | None = None
    descricao_md: str | None = None
    qtd_questoes_prova: float | None = None
    peso_pontuacao: float | None = None
    excluido: bool | None = None
    filhos: list[NoIn] = []


class EditalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str
    orgao: str | None = None
    cargo: str | None = None
    banca: str | None = None
    ano: int | None = None
    descricao_md: str | None = None
    texto_original_md: str | None = None
    observacoes_aluno_md: str | None = None
    formato_prova: dict[str, Any] | None = None
    ciclo_intervalo_dias: int | None = None
    pct_revisao_em_sessao: int | None = None
    limiar_acerto_discursiva: int | None = None
    regras_simulado: dict[str, Any] | None = None
    controle_tempo: bool | None = None
    tempo_alvo_s: int | None = Field(None, description="Tempo-alvo por questão, em segundos; nulo = duração do simulado ÷ total de questões")
    arvore: list[NoIn] = []


class EditalPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str | None = None
    orgao: str | None = None
    cargo: str | None = None
    banca: str | None = None
    ano: int | None = None
    descricao_md: str | None = None
    texto_original_md: str | None = None
    observacoes_aluno_md: str | None = None
    formato_prova: dict[str, Any] | None = None
    ciclo_intervalo_dias: int | None = None
    pct_revisao_em_sessao: int | None = None
    limiar_acerto_discursiva: int | None = None
    regras_simulado: dict[str, Any] | None = None
    controle_tempo: bool | None = None
    tempo_alvo_s: int | None = Field(None, description="Tempo-alvo por questão, em segundos; nulo = duração do simulado ÷ total de questões")
    arquivado: bool | None = None


def _no_para_dict(no: NoIn) -> dict[str, Any]:
    d = no.model_dump(exclude_unset=True, exclude={"filhos"})
    d["filhos"] = [_no_para_dict(f) for f in no.filhos]
    return d


def _detalhe(db, edital) -> dict:
    return {**editais.edital_dict(edital, detalhado=True), "arvore": editais.arvore(db, edital)}


@router.get("/editais", tags=["Editais"], summary="Lista editais da instância (todos são visíveis)")
def listar(
    conta: ContaAtual,
    db: Db,
    meus: bool = False,
    aluno_id: int | None = None,
    professor_id: int | None = None,
    busca: str | None = None,
    incluir_arquivados: bool = False,
    cursor: str | None = None,
    limite: int | None = None,
) -> dict:
    if meus:
        if conta.papel == "aluno":
            aluno_id = conta.id
        else:
            professor_id = conta.id
    itens, proximo = editais.listar(
        db,
        conta,
        aluno_id=aluno_id,
        professor_id=professor_id,
        busca=busca,
        incluir_arquivados=incluir_arquivados,
        cursor=cursor,
        limite=limite,
    )
    return {"itens": [editais.edital_dict(e) for e in itens], "proximo_cursor": proximo}


@router.post("/editais", status_code=201, tags=["Editais"], summary="Cria edital com árvore e regras")
def criar(dados: EditalIn, aluno: Aluno, db: Db) -> dict:
    corpo = dados.model_dump(exclude_unset=True, exclude={"arvore"})
    corpo["arvore"] = [_no_para_dict(n) for n in dados.arvore]
    return _detalhe(db, editais.criar(db, aluno, corpo))


@router.get("/editais/{edital_id}", tags=["Editais"])
def ver(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return _detalhe(db, editais.obter(db, conta, edital_id))


@router.patch("/editais/{edital_id}", tags=["Editais"], summary="Metadados e configuração (dono)")
def atualizar(edital_id: int, dados: EditalPatch, conta: ContaAtual, db: Db) -> dict:
    return _detalhe(db, editais.atualizar(db, conta, edital_id, dados.model_dump(exclude_unset=True)))


class CopiaIn(BaseModel):
    titulo: str | None = None
    ciclo_intervalo_dias: int | None = None


@router.post("/editais/{edital_id}/copiar", status_code=201, tags=["Editais"])
def copiar(edital_id: int, dados: CopiaIn, aluno: Aluno, db: Db) -> dict:
    novo = editais.copiar(db, aluno, edital_id, titulo=dados.titulo, ciclo_intervalo_dias=dados.ciclo_intervalo_dias)
    return _detalhe(db, novo)


@router.get("/editais/{edital_id}/arvore", tags=["Editais"])
def ver_arvore(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return {"arvore": editais.arvore(db, editais.obter(db, conta, edital_id))}


class ArvoreIn(BaseModel):
    arvore: list[NoIn]
    reclassificar_para: int | None = None
    confirmar_remocao_classificacao: bool = False


@router.put("/editais/{edital_id}/arvore", tags=["Editais"], summary="Substitui a árvore (temas com id são mantidos)")
def substituir_arvore(edital_id: int, dados: ArvoreIn, conta: ContaAtual, db: Db) -> dict:
    nova = editais.substituir_arvore(
        db,
        conta,
        edital_id,
        [_no_para_dict(n) for n in dados.arvore],
        reclassificar_para=dados.reclassificar_para,
        confirmar_remocao_classificacao=dados.confirmar_remocao_classificacao,
    )
    return {"arvore": nova}


class NoNovo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str
    pai_id: int | None = None
    codigo: str | None = None
    descricao_md: str | None = None
    ordem: int | None = None
    qtd_questoes_prova: float | None = None
    peso_pontuacao: float | None = None
    excluido: bool | None = None


class NoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str | None = None
    pai_id: int | None = None
    codigo: str | None = None
    descricao_md: str | None = None
    ordem: int | None = None
    qtd_questoes_prova: float | None = None
    peso_pontuacao: float | None = None
    excluido: bool | None = None


@router.post("/editais/{edital_id}/nos", status_code=201, tags=["Editais"])
def criar_no(edital_id: int, dados: NoNovo, conta: ContaAtual, db: Db) -> dict:
    return editais.no_dict(editais.criar_no(db, conta, edital_id, dados.model_dump(exclude_unset=True)))


@router.patch("/editais/{edital_id}/nos/{no_id}", tags=["Editais"], summary="Renomeia, move ou reordena um tema")
def atualizar_no(edital_id: int, no_id: int, dados: NoPatch, conta: ContaAtual, db: Db) -> dict:
    return editais.no_dict(editais.atualizar_no(db, conta, edital_id, no_id, dados.model_dump(exclude_unset=True)))


@router.delete("/editais/{edital_id}/nos/{no_id}", tags=["Editais"], summary="Exclui o tema e sua subárvore")
def excluir_no(
    edital_id: int,
    no_id: int,
    conta: ContaAtual,
    db: Db,
    reclassificar_para: int | None = None,
    confirmar_remocao_classificacao: bool = False,
) -> dict:
    return editais.excluir_no(
        db,
        conta,
        edital_id,
        no_id,
        reclassificar_para=reclassificar_para,
        confirmar_remocao_classificacao=confirmar_remocao_classificacao,
    )


# --------------------------------------------------------------------------- pedidos de ajuda


class PedidoIn(BaseModel):
    edital_id: int
    professor_id: int | None = None
    professor_login: str | None = None
    mensagem: str | None = None


@router.post("/pedidos", status_code=201, tags=["Pedidos"])
def criar_pedido(dados: PedidoIn, aluno: Aluno, db: Db) -> dict:
    pedido = pedidos.criar(
        db,
        aluno,
        dados.edital_id,
        professor_id=dados.professor_id,
        professor_login=dados.professor_login,
        mensagem=dados.mensagem,
    )
    return pedidos.pedido_dict(pedido)


@router.get("/pedidos", tags=["Pedidos"], summary="Pedidos feitos (aluno) ou recebidos (professor)")
def listar_pedidos(conta: ContaAtual, db: Db, status: str | None = None) -> dict:
    return {"itens": [pedidos.pedido_dict(p) for p in pedidos.listar(db, conta, status)]}


@router.post("/pedidos/{pedido_id}/aceitar", tags=["Pedidos"])
def aceitar_pedido(pedido_id: int, professor: Professor, db: Db) -> dict:
    return pedidos.pedido_dict(pedidos.aceitar(db, professor, pedido_id))


@router.post("/pedidos/{pedido_id}/recusar", tags=["Pedidos"])
def recusar_pedido(pedido_id: int, professor: Professor, db: Db) -> dict:
    return pedidos.pedido_dict(pedidos.recusar(db, professor, pedido_id))


@router.post("/pedidos/{pedido_id}/cancelar", tags=["Pedidos"])
def cancelar_pedido(pedido_id: int, aluno: Aluno, db: Db) -> dict:
    return pedidos.pedido_dict(pedidos.cancelar(db, aluno, pedido_id))
