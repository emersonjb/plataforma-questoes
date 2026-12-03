"""Web: banco de questões, textos-base, importação, imagens e pré-visualização."""
from __future__ import annotations

import string
from typing import Annotated, Any

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from markupsafe import escape

from app.config import get_settings
from app.markdown import renderizar_bloco
from app.services import assets, editais, listas, permissoes, questoes
from app.services.erros import ErroDominio, Invalido
from app.web.comum import Csrf, Db, Leitor, ProfessorWeb, contagem, erro_de_formulario, novo_router, redirecionar, render
from app.web.editais import _nos_planos

router = novo_router()
LETRAS = string.ascii_uppercase[:5]


@router.post("/previa", dependencies=[Csrf])
async def previa(request: Request, conta: Leitor):
    """Pré-visualização de Markdown (fórmulas, tabelas e imagens) para formulários de texto longo."""
    f = await request.form()
    texto = str(f.get(str(f.get("campo", "")), ""))
    if not texto.strip():
        return HTMLResponse('<p class="fraco pequeno">Nada para pré-visualizar.</p>')
    return HTMLResponse(f'<div class="cartao">{renderizar_bloco(texto)}</div>')


@router.get("/assets/{asset_id}", response_class=FileResponse)
def ver_asset(db: Db, conta: Leitor, asset_id: int):
    asset, caminho = assets.obter(db, conta, asset_id)
    return FileResponse(caminho, media_type=asset.mime, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/assets/enviar", dependencies=[Csrf])
async def enviar_asset(db: Db, conta: Leitor, arquivo: UploadFile = File(...)):
    limite = get_settings().max_upload_bytes
    try:
        conteudo = await arquivo.read(limite + 1)
        asset = assets.salvar(db, conta, conteudo)
    except ErroDominio as e:
        db.rollback()
        return HTMLResponse(f'<div class="alerta erro">{escape(e.mensagem)}</div>')
    trecho = f"![descrição](asset:{asset.id})"
    return HTMLResponse(
        f'<div class="alerta ok">Imagem enviada. Cole no texto: <code class="segredo">{escape(trecho)}</code></div>'
    )


# --------------------------------------------------------------------------- listagem


def _base(db, conta, edital_id: int) -> dict[str, Any]:
    edital = editais.obter(db, conta, edital_id)
    arvore = editais.arvore(db, edital)
    return {
        "edital": edital,
        "nos_planos": _nos_planos(arvore),
        "vinculado": permissoes.eh_professor_vinculado(conta, edital),
        "ver_gabarito": conta.papel == "professor",
    }


@router.get("/editais/{edital_id}/questoes")
def listar(
    request: Request,
    db: Db,
    conta: Leitor,
    edital_id: int,
    no_id: str = "",
    tipo: str = "",
    texto: str = "",
    cursor: str | None = None,
    correcao_id: str = "",
    lista_id: str = "",
):
    ctx = _base(db, conta, edital_id)
    itens, proximo = questoes.listar(
        db, conta, edital_id, no_id=int(no_id) if no_id else None, tipo=tipo or None, texto=texto, cursor=cursor, limite=20
    )
    editaveis = []
    if ctx["vinculado"]:  # listas que ainda aceitam questões novas (o aluno não começou)
        editaveis = [x for x in listas.listar(db, conta, edital_id, incluir_arquivadas=False) if not listas.comecada(x)]
    return render(
        request,
        "questoes.html",
        questoes=itens,
        proximo=proximo,
        no_id=int(no_id) if no_id else None,
        tipo=tipo,
        texto=texto,
        listas_editaveis=editaveis,
        correcao_id=int(correcao_id) if correcao_id.isdigit() else None,
        lista_id=int(lista_id) if lista_id.isdigit() else None,
        **ctx,
    )


@router.get("/questoes/{questao_id}")
def ver(request: Request, db: Db, conta: Leitor, questao_id: int):
    q = questoes.obter(db, conta, questao_id)
    ctx = _base(db, conta, q.edital_id)
    hist = questoes.historico(db, conta, q.id) if ctx["ver_gabarito"] else []
    return render(request, "questao.html", q=q, historico=hist, **ctx)


# --------------------------------------------------------------------------- formulário


def _dados_do_form(f, tipo: str) -> dict[str, Any]:
    ano = str(f.get("origem_ano", "")).strip()
    try:
        origem_ano = int(ano) if ano else None
    except ValueError as e:
        raise Invalido("Ano de origem deve ser um número") from e
    tb = str(f.get("texto_base_id", "")).strip()
    dados: dict[str, Any] = {
        "enunciado_md": f.get("enunciado_md", ""),
        "texto_base_id": int(tb) if tb else None,
        "origem": f.get("origem", ""),
        "origem_banca": f.get("origem_banca") or None,
        "origem_orgao": f.get("origem_orgao") or None,
        "origem_cargo": f.get("origem_cargo") or None,
        "origem_ano": origem_ano,
        "origem_referencia": f.get("origem_referencia") or None,
        "nos": [int(n) for n in f.getlist("nos")],
    }
    if tipo == "multipla_escolha":
        dados["alternativas"] = [
            {"letra": letra, "texto_md": str(f.get(f"alt_{letra}", ""))}
            for letra in LETRAS
            if str(f.get(f"alt_{letra}", "")).strip()
        ]
    if tipo == "discursiva":
        dados["padrao_resposta_md"] = f.get("padrao_resposta_md") or None
    return dados


def _form(request, db, conta, edital_id, *, q=None, tipo, dados, erro=None, status=200):
    ctx = _base(db, conta, edital_id)
    permissoes.exigir_professor_vinculado(conta, ctx["edital"])
    alternativas = {a["letra"]: a["texto_md"] for a in (dados.get("alternativas") or [])}
    return render(
        request,
        "questao_form.html",
        status,
        q=q,
        tipo=tipo,
        dados=dados,
        alternativas=alternativas,
        letras=LETRAS,
        textos_base=questoes.listar_textos_base(db, conta, edital_id),
        erro=erro,
        **ctx,
    )


@router.get("/editais/{edital_id}/questoes/nova")
def nova_form(request: Request, db: Db, conta: ProfessorWeb, edital_id: int, tipo: str = "multipla_escolha", no_id: str = ""):
    if tipo not in editais.TIPOS_QUESTAO:
        tipo = "multipla_escolha"
    dados = {"origem": "professor", "nos": [int(no_id)] if no_id else []}
    return _form(request, db, conta, edital_id, tipo=tipo, dados=dados)


@router.post("/editais/{edital_id}/questoes/nova", dependencies=[Csrf])
async def nova(request: Request, db: Db, conta: ProfessorWeb, edital_id: int):
    f = await request.form()
    tipo = str(f.get("tipo", ""))
    dados: dict[str, Any] = {}
    try:
        dados = _dados_do_form(f, tipo)
        dados["gabarito"] = str(f.get("gabarito", "")).strip() or None
        (q,) = questoes.criar_lote(db, conta, edital_id, [{"tipo": tipo, **dados}])
    except ErroDominio as e:
        erro = erro_de_formulario(request, e).removeprefix("Questão 1: ")
        return _form(request, db, conta, edital_id, tipo=tipo, dados={**dados, "gabarito": f.get("gabarito", "")}, erro=erro, status=400)
    if f.get("acao") == "salvar_e_nova":
        no = dados["nos"][0] if dados["nos"] else ""
        return redirecionar(f"/editais/{edital_id}/questoes/nova?tipo={tipo}&no_id={no}", f"Questão #{q.id} criada.")
    return redirecionar(f"/questoes/{q.id}", "Questão criada.")


@router.get("/questoes/{questao_id}/editar")
def editar_form(request: Request, db: Db, conta: ProfessorWeb, questao_id: int):
    q = questoes.obter(db, conta, questao_id)
    dados = questoes.questao_dict(q)
    dados["nos"] = [n.id for n in q.nos]
    dados["texto_base_id"] = q.texto_base_id
    return _form(request, db, conta, q.edital_id, q=q, tipo=q.tipo, dados=dados)


@router.post("/questoes/{questao_id}/editar", dependencies=[Csrf])
async def editar(request: Request, db: Db, conta: ProfessorWeb, questao_id: int):
    f = await request.form()
    q = questoes.obter(db, conta, questao_id)
    edital_id, tipo = q.edital_id, q.tipo
    dados: dict[str, Any] = {}
    try:
        dados = _dados_do_form(f, tipo)
        questoes.editar(db, conta, questao_id, dados, str(f.get("motivo_md", "")) or None)
    except ErroDominio as e:
        erro = erro_de_formulario(request, e)
        return _form(request, db, conta, edital_id, q=questoes.obter(db, conta, questao_id), tipo=tipo, dados=dados, erro=erro, status=400)
    return redirecionar(f"/questoes/{questao_id}", "Questão atualizada.")


@router.post("/questoes/{questao_id}/gabarito", dependencies=[Csrf])
def alterar_gabarito(
    db: Db, conta: ProfessorWeb, questao_id: int, gabarito: Annotated[str, Form()], motivo_md: Annotated[str, Form()] = ""
):
    try:
        questoes.alterar_gabarito(db, conta, questao_id, gabarito, motivo_md)
    except Invalido as e:
        db.rollback()
        return redirecionar(f"/questoes/{questao_id}", e.mensagem)
    return redirecionar(f"/questoes/{questao_id}", "Gabarito alterado; tentativas, simulados e revisões foram recalculados.")


@router.post("/questoes/{questao_id}/anulacao", dependencies=[Csrf])
def anulacao(
    db: Db, conta: ProfessorWeb, questao_id: int, acao: Annotated[str, Form()], motivo_md: Annotated[str, Form()] = ""
):
    try:
        if acao == "reativar":
            questoes.reativar(db, conta, questao_id, motivo_md)
            msg = "Questão reativada."
        else:
            questoes.anular(db, conta, questao_id, motivo_md)
            msg = "Questão anulada; tentativas, simulados e revisões foram recalculados."
    except Invalido as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(f"/questoes/{questao_id}", msg)


# --------------------------------------------------------------------------- textos-base


@router.get("/editais/{edital_id}/textos-base")
def textos_base(request: Request, db: Db, conta: Leitor, edital_id: int):
    ctx = _base(db, conta, edital_id)
    return render(request, "textos_base.html", textos=questoes.listar_textos_base(db, conta, edital_id), **ctx)


@router.post("/editais/{edital_id}/textos-base", dependencies=[Csrf])
def criar_texto_base(
    db: Db, conta: ProfessorWeb, edital_id: int, conteudo_md: Annotated[str, Form()], titulo: Annotated[str, Form()] = ""
):
    try:
        questoes.criar_texto_base(db, conta, edital_id, titulo, conteudo_md)
    except Invalido as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}/textos-base", e.mensagem)
    return redirecionar(f"/editais/{edital_id}/textos-base", "Texto-base criado.")


@router.post("/textos-base/{texto_base_id}", dependencies=[Csrf])
def editar_texto_base(
    db: Db, conta: ProfessorWeb, texto_base_id: int, conteudo_md: Annotated[str, Form()], titulo: Annotated[str, Form()] = ""
):
    tb = questoes.editar_texto_base(db, conta, texto_base_id, titulo, conteudo_md)
    return redirecionar(f"/editais/{tb.edital_id}/textos-base", "Texto-base atualizado.")


# --------------------------------------------------------------------------- importação


@router.get("/editais/{edital_id}/importar")
def importar_form(
    request: Request,
    db: Db,
    conta: ProfessorWeb,
    edital_id: int,
    texto: str = "",
    banca: str = "",
    ano: str = "",
    origem_edital: str = "",
    cursor: str | None = None,
):
    ctx = _base(db, conta, edital_id)
    permissoes.exigir_professor_vinculado(conta, ctx["edital"])
    achadas, proximo = [], None
    buscou = any((texto, banca, ano, origem_edital))
    if buscou:
        achadas, proximo = questoes.buscar(
            db,
            conta,
            texto=texto,
            banca=banca,
            ano=int(ano) if ano.isdigit() else None,
            edital_id=int(origem_edital) if origem_edital.isdigit() else None,
            excluir_edital_id=edital_id,
            cursor=cursor,
            limite=30,
        )
    return render(
        request, "importar.html", achadas=achadas, proximo=proximo, buscou=buscou,
        texto=texto, banca=banca, ano=ano, origem_edital=origem_edital, **ctx,
    )  # fmt: skip


@router.post("/editais/{edital_id}/importar", dependencies=[Csrf])
async def importar(request: Request, db: Db, conta: ProfessorWeb, edital_id: int):
    f = await request.form()
    ids = [int(i) for i in f.getlist("questao_id")]
    destino = str(f.get("no_id", "")).strip()
    try:
        if not ids:
            raise Invalido("Selecione ao menos uma questão")
        r = questoes.importar(
            db, conta, edital_id, [{"questao_id": i, "nos": [int(destino)] if destino else []} for i in ids]
        )
    except ErroDominio as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}/importar", e.mensagem)
    msg = f"{contagem(len(r['criadas']), 'questão importada', 'questões importadas')}."
    if r["ignoradas"]:
        msg += f" {contagem(len(r['ignoradas']), 'ignorada', 'ignoradas')}."
    return redirecionar(f"/editais/{edital_id}/questoes", msg)
