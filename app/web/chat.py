"""Web: chat com o professor e materiais (SPEC §6.12, §7). Mensagens gravadas aqui têm origem `site`."""
from __future__ import annotations

import secrets
from typing import Annotated, Any

from fastapi import File, Form, Request, UploadFile
from starlette.datastructures import UploadFile as UploadStarlette

from app.db.models import Conversa
from app.http import download_seguro
from app.services import chat, correcao, materiais, permissoes
from app.services.erros import ErroDominio, NaoEncontrado
from app.web.comum import Csrf, Db, Leitor, ProfessorWeb, erro_de_formulario, novo_router, redirecionar, render

router = novo_router()

ORIGEM = "site"


def _url(edital_id: int, conversa_id: int | None = None) -> str:
    return f"/editais/{edital_id}/conversa" + (f"?conversa_id={conversa_id}" if conversa_id else "")


def _contexto(db, conta, edital_id: int, conversa_id: int | None = None, antes_de: int | None = None) -> dict[str, Any]:
    edital = chat.edital_do_chat(db, conta, edital_id)
    aberta = chat.conversa_aberta(db, edital.id)
    atual = aberta or chat.ultima_conversa(db, edital.id)
    conversa = atual
    if conversa_id is not None:
        conversa = db.get(Conversa, conversa_id)
        if conversa is None or conversa.edital_id != edital.id:
            raise NaoEncontrado("Conversa não encontrada neste edital")
    mensagens, anterior = chat.mensagens(db, conta, edital.id, conversa.id, antes_de, 200) if conversa else ([], None)
    chat.marcar_lido(db, conta, edital)
    return {
        "edital": edital,
        "conversa": conversa,
        "aberta": aberta,
        # Só a conversa atual (ou a página vazia) se atualiza sozinha; conversas antigas são estáticas.
        "ao_vivo": antes_de is None and (conversa is None or (atual is not None and conversa.id == atual.id)),
        "mensagens": mensagens,
        "anterior": anterior,
        "dono": permissoes.eh_dono(conta, edital),
        "vinculado": permissoes.eh_professor_vinculado(conta, edital),
    }


def _pagina(request: Request, db, conta, edital_id: int, conversa_id=None, antes_de=None, status=200, **extra):
    ctx = _contexto(db, conta, edital_id, conversa_id, antes_de)
    conversas, _ = chat.listar_conversas(db, conta, edital_id, limite=50)
    return render(
        request,
        "chat.html",
        status,
        **ctx,
        conversas=conversas,
        chave=secrets.token_urlsafe(16),  # gerada ao renderizar: o clique duplo não duplica a mensagem
        limite_mb=materiais.limite_bytes(db) // (1024 * 1024),
        **{"rascunho": "", **extra},
    )


def _inteiro(valor: str) -> int | None:
    return int(valor) if valor.isdigit() else None


# --------------------------------------------------------------------------- chat


@router.get("/conversas")
def conversas(request: Request, db: Db, conta: Leitor):
    """Atalho: os editais com chat do aluno (ou vinculados ao professor) e o que há de novo em cada um."""
    if conta.papel == "aluno":
        itens = correcao.pendencias_do_aluno(db, conta)["editais"]
    else:
        itens = correcao.pendencias(db, conta)["editais"]
    return render(request, "conversas.html", itens=itens)


@router.get("/editais/{edital_id}/conversa")
def conversa(request: Request, db: Db, conta: Leitor, edital_id: int, conversa_id: str = "", antes_de: str = ""):
    return _pagina(request, db, conta, edital_id, _inteiro(conversa_id), _inteiro(antes_de))


@router.get("/editais/{edital_id}/conversa/atual")
def conversa_atual(request: Request, db: Db, conta: Leitor, edital_id: int):
    """Fragmento da conversa atual, atualizado periodicamente pela página (HTMX)."""
    return render(request, "_chat_conversa.html", **_contexto(db, conta, edital_id))


@router.post("/editais/{edital_id}/conversa", dependencies=[Csrf])
async def enviar(request: Request, db: Db, conta: Leitor, edital_id: int):
    f = await request.form()
    conteudo, chave = str(f.get("conteudo_md", "")), str(f.get("chave", ""))
    if chave and chat.mensagem_por_chave(db, conta, edital_id, chave) is not None:
        return redirecionar(_url(edital_id))  # formulário enviado duas vezes
    try:
        anexos = []
        arquivo = f.get("arquivo")
        if conta.papel == "professor" and isinstance(arquivo, UploadStarlette) and arquivo.filename:
            dados = await arquivo.read(materiais.limite_bytes(db) + 1)
            nome = str(f.get("nome_material", "")).strip() or arquivo.filename
            m = materiais.criar(db, conta, edital_id, nome, str(f.get("descricao_material", "")), arquivo.filename, dados)
            anexos.append(m.id)
        chat.registrar(db, conta, edital_id, conteudo, chave, ORIGEM, None, anexos or None)
    except ErroDominio as e:
        erro = erro_de_formulario(request, e)
        return _pagina(request, db, conta, edital_id, status=400, erro=erro, rascunho=conteudo)
    return redirecionar(_url(edital_id))


@router.post("/conversas/{conversa_id}/encerrar", dependencies=[Csrf])
def encerrar(db: Db, conta: Leitor, conversa_id: int):
    c = chat.encerrar(db, conta, conversa_id)
    return redirecionar(_url(c.edital_id), f"Conversa {c.numero} encerrada.")


@router.post("/conversas/{conversa_id}/tratar", dependencies=[Csrf])
def tratar(db: Db, conta: ProfessorWeb, conversa_id: int):
    c = chat.marcar_tratada(db, conta, conversa_id)
    return redirecionar(_url(c.edital_id, c.id), f"Conversa {c.numero} marcada como tratada.")


# --------------------------------------------------------------------------- materiais


def _pagina_materiais(request: Request, db, conta, edital_id: int, status=200, **extra):
    itens = materiais.listar(db, conta, edital_id)
    edital = chat.edital_do_chat(db, conta, edital_id)
    return render(
        request,
        "materiais.html",
        status,
        edital=edital,
        itens=itens,
        vinculado=permissoes.eh_professor_vinculado(conta, edital),
        dono=permissoes.eh_dono(conta, edital),
        limite_mb=materiais.limite_bytes(db) // (1024 * 1024),
        **extra,
    )


@router.get("/editais/{edital_id}/materiais")
def materiais_pagina(request: Request, db: Db, conta: Leitor, edital_id: int):
    return _pagina_materiais(request, db, conta, edital_id)


@router.post("/editais/{edital_id}/materiais", dependencies=[Csrf])
async def material_enviar(
    request: Request,
    db: Db,
    conta: ProfessorWeb,
    edital_id: int,
    arquivo: Annotated[UploadFile, File()],
    nome: Annotated[str, Form()] = "",
    descricao_md: Annotated[str, Form()] = "",
):
    try:
        dados = await arquivo.read(materiais.limite_bytes(db) + 1)
        materiais.criar(db, conta, edital_id, nome.strip() or arquivo.filename, descricao_md, arquivo.filename, dados)
    except ErroDominio as e:
        erro = erro_de_formulario(request, e)
        return _pagina_materiais(request, db, conta, edital_id, 400, erro=erro)
    return redirecionar(f"/editais/{edital_id}/materiais", "Material enviado.")


@router.post("/materiais/{material_id}/editar", dependencies=[Csrf])
def material_editar(
    db: Db, conta: ProfessorWeb, material_id: int, nome: Annotated[str, Form()], descricao_md: Annotated[str, Form()] = ""
):
    try:
        m = materiais.editar(db, conta, material_id, nome, descricao_md)
        destino, msg = m.edital_id, "Material atualizado."
    except ErroDominio as e:
        db.rollback()
        destino, msg = materiais.obter(db, conta, material_id).edital_id, e.mensagem
    return redirecionar(f"/editais/{destino}/materiais", msg)


@router.post("/materiais/{material_id}/excluir", dependencies=[Csrf])
def material_excluir(db: Db, conta: ProfessorWeb, material_id: int):
    m = materiais.excluir(db, conta, material_id)
    return redirecionar(f"/editais/{m.edital_id}/materiais", f"Material “{m.nome}” excluído.")


@router.get("/materiais/{material_id}/baixar")
def material_baixar(db: Db, conta: Leitor, material_id: int):
    m = materiais.obter(db, conta, material_id)
    return download_seguro(materiais.caminho_no_disco(m), m.nome_arquivo)
