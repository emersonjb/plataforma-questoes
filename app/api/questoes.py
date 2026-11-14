"""REST: questões, textos-base e assets."""
from __future__ import annotations

from typing import Any

from fastapi import File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

from app.api.comum import ContaAtual, Db, Professor, novo_router
from app.config import get_settings
from app.services import assets, questoes
from app.services.erros import Invalido

router = novo_router()


def _ver_gabarito(conta, pedido: bool) -> bool:
    """Professores sempre veem o gabarito; alunos só se pedirem explicitamente."""
    return conta.papel == "professor" or pedido


class QuestaoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo: str
    enunciado_md: str
    alternativas: list[dict[str, Any]] | None = None
    gabarito: str | None = None
    padrao_resposta_md: str | None = None
    texto_base_id: int | None = None
    origem: str
    origem_banca: str | None = None
    origem_orgao: str | None = None
    origem_cargo: str | None = None
    origem_ano: int | None = None
    origem_referencia: str | None = None
    nos: list[int] = []


class QuestoesLote(BaseModel):
    questoes: list[QuestaoIn]


class QuestaoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enunciado_md: str | None = None
    alternativas: list[dict[str, Any]] | None = None
    padrao_resposta_md: str | None = None
    texto_base_id: int | None = None
    origem: str | None = None
    origem_banca: str | None = None
    origem_orgao: str | None = None
    origem_cargo: str | None = None
    origem_ano: int | None = None
    origem_referencia: str | None = None
    nos: list[int] | None = None
    motivo_md: str | None = None


@router.get("/editais/{edital_id}/questoes", tags=["Questões"], summary="Questões do edital (no_id inclui a subárvore)")
def listar(
    edital_id: int,
    conta: ContaAtual,
    db: Db,
    no_id: int | None = None,
    sem_classificacao: bool = False,
    tipo: str | None = None,
    origem: str | None = None,
    anulada: bool | None = None,
    texto: str | None = None,
    com_gabarito: bool = False,
    cursor: str | None = None,
    limite: int | None = None,
) -> dict:
    itens, proximo = questoes.listar(
        db,
        conta,
        edital_id,
        no_id=no_id,
        sem_classificacao=sem_classificacao,
        tipo=tipo,
        origem=origem,
        anulada=anulada,
        texto=texto,
        cursor=cursor,
        limite=limite,
    )
    ver = _ver_gabarito(conta, com_gabarito)
    return {"itens": [questoes.questao_dict(q, ver, db) for q in itens], "proximo_cursor": proximo}


@router.post("/editais/{edital_id}/questoes", status_code=201, tags=["Questões"], summary="Cria questões em lote")
def criar(edital_id: int, dados: QuestoesLote, professor: Professor, db: Db) -> dict:
    criadas = questoes.criar_lote(db, professor, edital_id, [q.model_dump() for q in dados.questoes])
    return {"itens": [questoes.questao_dict(q, True, db) for q in criadas]}


class ImportacaoItem(BaseModel):
    questao_id: int
    nos: list[int] = []


class ImportacaoIn(BaseModel):
    itens: list[ImportacaoItem]


@router.post(
    "/editais/{edital_id}/questoes/importar",
    status_code=201,
    tags=["Questões"],
    summary="Importa cópias de questões de outros editais",
)
def importar(edital_id: int, dados: ImportacaoIn, professor: Professor, db: Db) -> dict:
    r = questoes.importar(db, professor, edital_id, [i.model_dump() for i in dados.itens])
    return {"criadas": [questoes.questao_dict(q, True, db) for q in r["criadas"]], "ignoradas": r["ignoradas"]}


@router.get("/questoes/busca", tags=["Questões"], summary="Busca em todos os editais da instância")
def buscar(
    conta: ContaAtual,
    db: Db,
    texto: str | None = None,
    edital_id: int | None = None,
    excluir_edital_id: int | None = None,
    tipo: str | None = None,
    origem: str | None = None,
    banca: str | None = None,
    orgao: str | None = None,
    cargo: str | None = None,
    ano: int | None = None,
    com_gabarito: bool = False,
    cursor: str | None = None,
    limite: int | None = None,
) -> dict:
    itens, proximo = questoes.buscar(
        db,
        conta,
        texto=texto,
        edital_id=edital_id,
        excluir_edital_id=excluir_edital_id,
        tipo=tipo,
        origem=origem,
        banca=banca,
        orgao=orgao,
        cargo=cargo,
        ano=ano,
        cursor=cursor,
        limite=limite,
    )
    ver = _ver_gabarito(conta, com_gabarito)
    return {"itens": [questoes.questao_dict(q, ver, db) for q in itens], "proximo_cursor": proximo}


@router.get("/questoes/{questao_id}", tags=["Questões"])
def ver(questao_id: int, conta: ContaAtual, db: Db, com_gabarito: bool = False) -> dict:
    return questoes.questao_dict(questoes.obter(db, conta, questao_id), _ver_gabarito(conta, com_gabarito), db)


@router.patch("/questoes/{questao_id}", tags=["Questões"], summary="Edita conteúdo e classificação")
def editar(questao_id: int, dados: QuestaoPatch, professor: Professor, db: Db) -> dict:
    mudancas = dados.model_dump(exclude_unset=True)
    motivo = mudancas.pop("motivo_md", None)
    return questoes.questao_dict(questoes.editar(db, professor, questao_id, mudancas, motivo), True, db)


class GabaritoIn(BaseModel):
    gabarito: str
    motivo_md: str
    recurso_id: int | None = None


@router.post("/questoes/{questao_id}/gabarito", tags=["Questões"], summary="Altera o gabarito e recalcula o histórico")
def alterar_gabarito(questao_id: int, dados: GabaritoIn, professor: Professor, db: Db) -> dict:
    q = questoes.alterar_gabarito(db, professor, questao_id, dados.gabarito, dados.motivo_md, dados.recurso_id)
    return questoes.questao_dict(q, True, db)


class MotivoIn(BaseModel):
    motivo_md: str
    recurso_id: int | None = None


@router.post("/questoes/{questao_id}/anular", tags=["Questões"], summary="Anula a questão e recalcula o histórico")
def anular(questao_id: int, dados: MotivoIn, professor: Professor, db: Db) -> dict:
    return questoes.questao_dict(questoes.anular(db, professor, questao_id, dados.motivo_md, dados.recurso_id), True, db)


@router.post("/questoes/{questao_id}/reativar", tags=["Questões"], summary="Desfaz uma anulação")
def reativar(questao_id: int, dados: MotivoIn, professor: Professor, db: Db) -> dict:
    return questoes.questao_dict(questoes.reativar(db, professor, questao_id, dados.motivo_md), True, db)


@router.get("/questoes/{questao_id}/historico", tags=["Questões"], summary="Log imutável de alterações")
def historico(questao_id: int, conta: ContaAtual, db: Db) -> dict:
    return {"itens": questoes.historico(db, conta, questao_id)}


# --------------------------------------------------------------------------- textos-base


class TextoBaseIn(BaseModel):
    titulo: str | None = None
    conteudo_md: str


class TextoBasePatch(BaseModel):
    titulo: str | None = None
    conteudo_md: str | None = None


@router.get("/editais/{edital_id}/textos-base", tags=["Questões"])
def listar_textos_base(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return {"itens": [questoes.texto_base_dict(t) for t in questoes.listar_textos_base(db, conta, edital_id)]}


@router.post("/editais/{edital_id}/textos-base", status_code=201, tags=["Questões"])
def criar_texto_base(edital_id: int, dados: TextoBaseIn, professor: Professor, db: Db) -> dict:
    return questoes.texto_base_dict(questoes.criar_texto_base(db, professor, edital_id, dados.titulo, dados.conteudo_md))


@router.patch("/textos-base/{texto_base_id}", tags=["Questões"])
def editar_texto_base(texto_base_id: int, dados: TextoBasePatch, professor: Professor, db: Db) -> dict:
    return questoes.texto_base_dict(
        questoes.editar_texto_base(db, professor, texto_base_id, dados.titulo, dados.conteudo_md)
    )


# --------------------------------------------------------------------------- assets


@router.post("/assets", status_code=201, tags=["Questões"], summary="Envia uma imagem (multipart, campo `arquivo`)")
async def enviar_asset(conta: ContaAtual, db: Db, arquivo: UploadFile = File(...)) -> dict:
    limite = get_settings().max_upload_bytes
    conteudo = await arquivo.read(limite + 1)
    if len(conteudo) > limite:
        raise Invalido(f"Imagem maior que o limite de {limite // (1024 * 1024)} MB", "arquivo_grande")
    return assets.asset_dict(assets.salvar(db, conta, conteudo))


@router.get("/assets/{asset_id}", tags=["Questões"], summary="Baixa a imagem (mesmo Bearer token)", response_class=FileResponse)
def baixar_asset(asset_id: int, conta: ContaAtual, db: Db):
    asset, caminho = assets.obter(db, conta, asset_id)
    return FileResponse(caminho, media_type=asset.mime, headers={"Cache-Control": "private, max-age=31536000, immutable"})
