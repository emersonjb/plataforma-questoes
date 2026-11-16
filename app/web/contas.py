"""Web: entrar, sair, cadastro, conta e administração."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import Form, Request

from app.services import config_global, contas
from app.services.erros import ErroDominio
from app.tempo import agora
from app.web.comum import (
    AdminWeb,
    ContaOpcional,
    Csrf,
    Db,
    Logado,
    destino_seguro,
    encerrar_sessao,
    erro_de_formulario,
    iniciar_sessao,
    novo_router,
    redirecionar,
    render,
)

router = novo_router()


@router.get("/entrar")
def entrar_form(request: Request, conta: ContaOpcional, proximo: str = "/"):
    if conta is not None:
        return redirecionar(destino_seguro(proximo))
    return render(request, "entrar.html", proximo=proximo)


@router.post("/entrar", dependencies=[Csrf])
def entrar(
    request: Request,
    db: Db,
    login: Annotated[str, Form()],
    senha: Annotated[str, Form()],
    proximo: Annotated[str, Form()] = "/",
):
    try:
        conta = contas.autenticar_senha(db, login, senha)
    except ErroDominio as e:
        return render(request, "entrar.html", 401, erro=e.mensagem, login=login, proximo=proximo)
    resposta = redirecionar(destino_seguro(proximo))
    iniciar_sessao(resposta, conta)
    return resposta


@router.post("/sair", dependencies=[Csrf])
def sair():
    resposta = redirecionar("/entrar")
    encerrar_sessao(resposta)
    return resposta


@router.get("/cadastro")
def cadastro_form(request: Request, db: Db, conta: ContaOpcional):
    if conta is not None:
        return redirecionar("/")
    return render(request, "cadastro.html", aberto=config_global.obter(db, "cadastro_aberto"), dados={})


@router.post("/cadastro", dependencies=[Csrf])
def cadastro(
    request: Request,
    db: Db,
    papel: Annotated[str, Form()],
    login: Annotated[str, Form()],
    nome_exibicao: Annotated[str, Form()],
    senha: Annotated[str, Form()],
    codigo_convite: Annotated[str, Form()] = "",
):
    dados = {"papel": papel, "login": login, "nome_exibicao": nome_exibicao, "codigo_convite": codigo_convite}
    try:
        if not senha:
            raise ErroDominio("Informe uma senha para usar a interface web")
        conta, token = contas.cadastrar(
            db, papel=papel, login=login, nome_exibicao=nome_exibicao, senha=senha, codigo_convite=codigo_convite or None
        )
    except ErroDominio as e:
        return render(
            request,
            "cadastro.html",
            400,
            erro=erro_de_formulario(request, e),
            aberto=config_global.obter(db, "cadastro_aberto"),
            dados=dados,
        )
    request.state.conta = conta
    resposta = render(request, "cadastro_ok.html", token=token)
    iniciar_sessao(resposta, conta)
    return resposta


# --------------------------------------------------------------------------- conta


def _pagina_conta(request: Request, db, conta, status: int = 200, **ctx):
    return render(request, "conta.html", status, tokens=contas.listar_tokens(db, conta), **ctx)


@router.get("/conta")
def conta_pagina(request: Request, db: Db, conta: Logado):
    return _pagina_conta(request, db, conta)


@router.post("/conta/senha", dependencies=[Csrf])
def conta_senha(
    request: Request,
    db: Db,
    conta: Logado,
    nova: Annotated[str, Form()],
    atual: Annotated[str, Form()] = "",
):
    try:
        contas.definir_senha(db, conta, nova, atual or None)
    except ErroDominio as e:
        return _pagina_conta(request, db, conta, 400, erro=erro_de_formulario(request, e))
    resposta = redirecionar("/conta", "Senha alterada.")
    iniciar_sessao(resposta, conta)  # a impressão da sessão muda com a senha
    return resposta


@router.post("/conta/tokens", dependencies=[Csrf])
def conta_criar_token(request: Request, db: Db, conta: Logado, nome: Annotated[str, Form()] = ""):
    _, claro = contas.criar_token(db, conta, nome)
    return _pagina_conta(request, db, conta, token_novo=claro)


@router.post("/conta/tokens/{token_id}/revogar", dependencies=[Csrf])
def conta_revogar_token(db: Db, conta: Logado, token_id: int):
    contas.revogar_token(db, conta, token_id)
    return redirecionar("/conta", "Token revogado.")


# --------------------------------------------------------------------------- admin


@router.get("/admin/contas")
def admin_contas(request: Request, db: Db, admin: AdminWeb):
    return render(request, "admin_contas.html", contas=contas.listar_contas(db, admin))


@router.post("/admin/contas/{conta_id}", dependencies=[Csrf])
def admin_alterar_conta(
    db: Db,
    admin: AdminWeb,
    conta_id: int,
    acao: Annotated[str, Form()],
    nova_senha: Annotated[str, Form()] = "",
):
    try:
        if acao == "desativar":
            contas.alterar_conta(db, admin, conta_id, ativa=False)
            msg = "Conta desativada."
        elif acao == "reativar":
            contas.alterar_conta(db, admin, conta_id, ativa=True)
            msg = "Conta reativada."
        else:
            contas.alterar_conta(db, admin, conta_id, nova_senha=nova_senha)
            msg = "Senha redefinida."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar("/admin/contas", msg)


@router.get("/admin/convites")
def admin_convites(request: Request, db: Db, admin: AdminWeb):
    return render(request, "admin_convites.html", convites=contas.listar_convites(db, admin))


@router.post("/admin/convites", dependencies=[Csrf])
def admin_criar_convite(request: Request, db: Db, admin: AdminWeb, validade_dias: Annotated[str, Form()] = ""):
    try:
        expira = agora() + timedelta(days=int(validade_dias)) if validade_dias.strip() else None
        _, codigo = contas.criar_convite(db, admin, expira)
    except (ErroDominio, ValueError) as e:
        db.rollback()
        return redirecionar("/admin/convites", getattr(e, "mensagem", "Validade inválida."))
    return render(request, "admin_convites.html", convites=contas.listar_convites(db, admin), codigo_novo=codigo)


@router.get("/admin/config")
def admin_config(request: Request, db: Db, admin: AdminWeb):
    return render(
        request, "admin_config.html", valores=config_global.obter_todos(db), descricoes=config_global.DESCRICOES
    )


@router.post("/admin/config", dependencies=[Csrf])
def admin_salvar_config(
    request: Request,
    db: Db,
    admin: AdminWeb,
    variacao_simulado_pct: Annotated[str, Form()],
    fsrs_retencao_desejada: Annotated[str, Form()],
    fuso_horario: Annotated[str, Form()],
    cadastro_aberto: Annotated[str, Form()] = "",
    material_max_mb: Annotated[str, Form()] = "",
):
    try:
        config_global.alterar(
            db,
            admin,
            {
                "cadastro_aberto": cadastro_aberto == "on",
                "variacao_simulado_pct": int(variacao_simulado_pct),
                "fsrs_retencao_desejada": float(fsrs_retencao_desejada.replace(",", ".")),
                "fuso_horario": fuso_horario.strip(),
                **({"material_max_mb": int(material_max_mb)} if material_max_mb.strip() else {}),
            },
        )
    except (ErroDominio, ValueError) as e:
        db.rollback()
        return render(
            request,
            "admin_config.html",
            400,
            erro=getattr(e, "mensagem", "Valor numérico inválido."),
            valores=config_global.obter_todos(db),
            descricoes=config_global.DESCRICOES,
        )
    return redirecionar("/admin/config", "Parâmetros salvos.")
