"""REST: chat com o professor, materiais e atividade recente (SPEC §6.12, §8).

Mensagens gravadas por aqui têm origem `agente` (a REST é usada por agentes; o site usa a web).
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import File, Form, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.comum import ContaAtual, Db, Professor, novo_router
from app.http import download_seguro
from app.services import atividade, chat, materiais

router = novo_router()

ORIGEM = "agente"


# --------------------------------------------------------------------------- chat


class MensagemIn(BaseModel):
    conteudo_md: str = Field(description="Markdown bruto. Mensagem do aluno: cópia literal do que ele escreveu.")
    chave_idempotencia: str = Field(description="Única por autor neste chat; numa nova tentativa, reuse a mesma chave")
    em_resposta_a: int | None = Field(
        None, description="Professor: número da mensagem do aluno respondida (obrigatório se houver mensagem sem resposta)"
    )
    materiais: list[int] = Field(default_factory=list, description="Professor: ids de materiais disponíveis para anexar")


@router.get("/editais/{edital_id}/chat", tags=["Chat"], summary="Resumo do chat: conversa aberta, sem resposta, novas, recentes")
def resumo(edital_id: int, conta: ContaAtual, db: Db, limite: int | None = None) -> dict[str, Any]:
    return chat.resumo(db, conta, edital_id, limite)


@router.get("/editais/{edital_id}/conversas", tags=["Chat"], summary="Conversas do chat, das mais recentes para as mais antigas")
def conversas(edital_id: int, conta: ContaAtual, db: Db, antes_de: int | None = None, limite: int | None = None) -> dict:
    itens, anterior = chat.listar_conversas(db, conta, edital_id, limite, antes_de)
    return {"itens": [chat.conversa_dict(c) for c in itens], "antes_de": anterior}


@router.get("/editais/{edital_id}/mensagens", tags=["Chat"], summary="Histórico paginado por número (ordem crescente)")
def mensagens(
    edital_id: int, conta: ContaAtual, db: Db, conversa_id: int | None = None, antes_de: int | None = None, limite: int | None = None
) -> dict:
    itens, anterior = chat.mensagens(db, conta, edital_id, conversa_id, antes_de, limite)
    return {
        "itens": [chat.mensagem_dict(m) for m in itens],
        "antes_de": anterior,
        "assets": chat.assets_das_mensagens(db, itens),
    }


@router.post("/editais/{edital_id}/mensagens", status_code=201, tags=["Chat"], summary="Registra uma mensagem (idempotente pela chave)")
def enviar(edital_id: int, dados: MensagemIn, conta: ContaAtual, db: Db, response: Response) -> dict:
    m, nova = chat.registrar(
        db, conta, edital_id, dados.conteudo_md, dados.chave_idempotencia, ORIGEM, dados.em_resposta_a, dados.materiais or None
    )
    if not nova:
        response.status_code = 200
    return {**chat.mensagem_dict(m), "nova": nova}


@router.post("/conversas/{conversa_id}/encerrar", tags=["Chat"], summary="Encerra a conversa aberta (aluno ou professor)")
def encerrar(conversa_id: int, conta: ContaAtual, db: Db) -> dict:
    return chat.conversa_dict(chat.encerrar(db, conta, conversa_id))


@router.post("/conversas/{conversa_id}/tratar", tags=["Chat"], summary="Marca a conversa encerrada como tratada (professor)")
def tratar(conversa_id: int, professor: Professor, db: Db) -> dict:
    return chat.conversa_dict(chat.marcar_tratada(db, professor, conversa_id))


# --------------------------------------------------------------------------- materiais


class PrepararIn(BaseModel):
    nome: str
    descricao_md: str = ""
    nome_arquivo: str


class MaterialPatch(BaseModel):
    nome: str | None = None
    descricao_md: str | None = None


async def _ler(arquivo: UploadFile, limite: int) -> bytes:
    return await arquivo.read(limite + 1)  # um byte a mais basta para recusar o que passa do limite


@router.get("/editais/{edital_id}/materiais", tags=["Materiais"], summary="Materiais disponíveis do edital")
def listar_materiais(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return {"itens": [materiais.material_dict(m) for m in materiais.listar(db, conta, edital_id)]}


@router.post("/editais/{edital_id}/materiais", status_code=201, tags=["Materiais"], summary="Envia um material (multipart: arquivo, nome, descricao_md)")
async def enviar_material(
    edital_id: int,
    professor: Professor,
    db: Db,
    arquivo: Annotated[UploadFile, File()],
    nome: Annotated[str, Form()],
    descricao_md: Annotated[str, Form()] = "",
) -> dict:
    conteudo = await _ler(arquivo, materiais.limite_bytes(db))
    return materiais.material_dict(materiais.criar(db, professor, edital_id, nome, descricao_md, arquivo.filename, conteudo))


@router.post("/editais/{edital_id}/materiais/preparar", status_code=201, tags=["Materiais"], summary="Prepara um material e devolve a URL de envio")
def preparar_material(edital_id: int, dados: PrepararIn, professor: Professor, db: Db) -> dict:
    m, token = materiais.preparar(db, professor, edital_id, dados.nome, dados.descricao_md, dados.nome_arquivo)
    return {"material": materiais.material_dict(m), "url_envio": materiais.url_de_envio(token), "expira_em": m.envio_expira_em}


@router.post(
    "/materiais/envio/{token}",
    tags=["Materiais"],
    summary="Recebe o arquivo de um material preparado (sem Bearer: a URL vale uma vez, por 15 minutos)",
)
async def receber_envio(token: str, db: Db, arquivo: Annotated[UploadFile, File()]) -> dict:
    conteudo = await _ler(arquivo, materiais.limite_bytes(db))
    return materiais.material_dict(materiais.receber_envio(db, token, conteudo))


@router.patch("/materiais/{material_id}", tags=["Materiais"], summary="Edita nome e descrição")
def editar_material(material_id: int, dados: MaterialPatch, professor: Professor, db: Db) -> dict:
    return materiais.material_dict(materiais.editar(db, professor, material_id, dados.nome, dados.descricao_md))


@router.delete("/materiais/{material_id}", tags=["Materiais"], summary="Exclui o material")
def excluir_material(material_id: int, professor: Professor, db: Db) -> dict:
    materiais.excluir(db, professor, material_id)
    return {"id": material_id, "removido": True}


@router.get("/materiais/{material_id}/arquivo", tags=["Materiais"], summary="Baixa o arquivo (mesmo Bearer token)", response_class=FileResponse)
def baixar_material(material_id: int, conta: ContaAtual, db: Db):
    m = materiais.obter(db, conta, material_id)
    return download_seguro(materiais.caminho_no_disco(m), m.nome_arquivo)


# --------------------------------------------------------------------------- atividade recente


@router.get("/editais/{edital_id}/atividade-recente", tags=["Estatísticas"], summary="Atividade recente do aluno no edital (professor)")
def atividade_recente(
    edital_id: int, professor: Professor, db: Db, questao_id: int | None = None, no_id: int | None = None, limite: int | None = None
) -> dict[str, Any]:
    return atividade.recente(db, professor, edital_id, questao_id, no_id, limite)
