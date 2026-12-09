"""Web do aluno: estudar, revisar erros, simulados e recursos."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, Response
from markupsafe import escape

from app.services import controle_tempo, editais, listas, permissoes, recursos, revisao, sessoes, simulado
from app.services.erros import Conflito, ErroDominio, Invalido
from app.web.comum import AlunoWeb, Csrf, Db, Leitor, ProfessorWeb, novo_router, redirecionar, render
from app.tempo import agora
from app.web.editais import _nos_planos

router = novo_router()


def _meus_editais(db, conta):
    itens, _ = editais.listar(db, conta, aluno_id=conta.id, limite=200)
    return itens


def _edital_escolhido(db, conta, edital_id: str, lista):
    if edital_id:
        return editais.obter(db, conta, int(edital_id))
    return lista[0] if len(lista) == 1 else None


def _tempo(edital) -> dict[str, Any]:
    """Controle de tempo na página (§6.14.3): `alvo_tempo` só com a opção ligada."""
    return {"tempo_ligado": edital.controle_tempo, "alvo_tempo": controle_tempo.alvo_efetivo(edital) if edital.controle_tempo else None}


def _inteiro_ou_nada(valor: Any) -> int | None:
    texto = str(valor or "")
    return int(texto) if texto.isdigit() else None


def _inteiro_opcional(valor: str, nome: str) -> int | None:
    if not valor.strip():
        return None
    try:
        return int(valor)
    except ValueError as e:
        raise Invalido(f"{nome} deve ser um número inteiro") from e


# --------------------------------------------------------------------------- estudar / revisar


@router.get("/estudar")
def estudar_form(request: Request, db: Db, conta: AlunoWeb, edital_id: str = ""):
    lista = _meus_editais(db, conta)
    edital = _edital_escolhido(db, conta, edital_id, lista)
    nos = _nos_planos(editais.arvore(db, edital)) if edital else []
    return render(request, "estudar.html", editais=lista, edital=edital, nos_planos=nos)


@router.post("/estudar", dependencies=[Csrf])
async def estudar(request: Request, db: Db, conta: AlunoWeb):
    f = await request.form()
    edital_id = int(str(f.get("edital_id", "0")) or 0)
    try:
        sessao = sessoes.criar_aberta(
            db,
            conta,
            edital_id,
            nos=[int(n) for n in f.getlist("nos")] or None,
            quantidade=_inteiro_opcional(str(f.get("quantidade", "")), "Quantidade"),
        )
    except ErroDominio as e:
        db.rollback()
        return redirecionar(f"/estudar?edital_id={edital_id}", e.mensagem)
    return redirecionar(f"/sessoes/{sessao.id}")


@router.get("/revisar")
def revisar_form(request: Request, db: Db, conta: AlunoWeb, edital_id: str = ""):
    lista = _meus_editais(db, conta)
    filas = {e.id: revisao.fila(db, conta.id, e) for e in lista}
    edital = _edital_escolhido(db, conta, edital_id, lista)
    nos = _nos_planos(editais.arvore(db, edital)) if edital else []
    return render(request, "revisar.html", editais=lista, edital=edital, nos_planos=nos, filas=filas)


@router.post("/revisar", dependencies=[Csrf])
async def revisar(request: Request, db: Db, conta: AlunoWeb):
    f = await request.form()
    edital_id = int(str(f.get("edital_id", "0")) or 0)
    try:
        sessao = sessoes.criar_erros(
            db,
            conta,
            edital_id,
            nos=[int(n) for n in f.getlist("nos")] or None,
            toda_a_fila=f.get("toda_a_fila") == "on",
            quantidade=_inteiro_opcional(str(f.get("quantidade", "")), "Quantidade"),
        )
    except ErroDominio as e:
        db.rollback()
        return redirecionar(f"/revisar?edital_id={edital_id}", e.mensagem)
    return redirecionar(f"/sessoes/{sessao.id}")


# --------------------------------------------------------------------------- sessão aberta / de erros


@router.get("/sessoes/{sessao_id}")
def sessao_pagina(request: Request, db: Db, conta: Leitor, sessao_id: int, q: str = "", depois: int = 0):
    sessao = sessoes.obter(db, conta, sessao_id)
    if sessao.tipo == "simulado":
        return redirecionar(f"/simulados/{sessao.id}")
    tentativas = sessoes.tentativas_da_sessao(db, sessao)
    eh_aluno = sessao.aluno_id == conta.id
    item = None
    if q.isdigit():
        item = next((i for i in sessao.itens if i.questao_id == int(q)), None)
    elif sessao.status == "em_andamento" and eh_aluno:
        item = sessoes.proxima_pendente(sessao, set(tentativas), depois)
    tentativa = tentativas.get(item.questao_id) if item else None
    if item is not None and tentativa is None and (sessao.status != "em_andamento" or not eh_aluno):
        item = None  # sessão encerrada: questões sem resposta não são mais exibidas
    recurso = None
    if tentativa is not None:
        recurso = next(iter(recursos.listar(db, conta, questao_id=item.questao_id)), None)
    estado = sessoes.sessao_dict(db, sessao, detalhada=False)
    return render(
        request,
        "sessao.html",
        sessao=sessao,
        estado=estado,
        item=item,
        tentativa=tentativa,
        tentativas=tentativas,
        recurso=recurso,
        eh_aluno=eh_aluno,
        pendentes=estado["total"] - estado["respondidas"],
        lista=listas.lista_da_sessao(db, sessao),
        alvo_da_questao=controle_tempo.alvo_da_questao,
        **_tempo(sessao.edital),
    )


@router.post("/sessoes/{sessao_id}/responder", dependencies=[Csrf])
def sessao_responder(
    db: Db,
    conta: AlunoWeb,
    sessao_id: int,
    questao_id: Annotated[int, Form()],
    resposta: Annotated[str, Form()] = "",
    duvidosa: Annotated[str, Form()] = "",
    comentario: Annotated[str, Form()] = "",
    tempo_gasto_s: Annotated[str, Form()] = "",
):
    try:
        sessoes.responder(
            db,
            conta,
            sessao_id,
            questao_id,
            resposta,
            duvidosa=duvidosa == "on",
            comentario=comentario,
            tempo_gasto_s=int(tempo_gasto_s) if tempo_gasto_s.isdigit() else None,
        )
    except (Invalido, Conflito) as e:
        db.rollback()
        return redirecionar(f"/sessoes/{sessao_id}?q={questao_id}", e.mensagem)
    return redirecionar(f"/sessoes/{sessao_id}?q={questao_id}")


@router.post("/sessoes/{sessao_id}/continuar", dependencies=[Csrf])
def sessao_continuar(db: Db, conta: AlunoWeb, sessao_id: int):
    r = sessoes.continuar(db, conta, sessao_id)
    return redirecionar(f"/sessoes/{sessao_id}", r["aviso"]["mensagem"] if r["aviso"] else None)


@router.post("/sessoes/{sessao_id}/encerrar", dependencies=[Csrf])
def sessao_encerrar(db: Db, conta: AlunoWeb, sessao_id: int):
    sessoes.encerrar(db, conta, sessao_id)
    return redirecionar(f"/sessoes/{sessao_id}", "Sessão encerrada.")


# --------------------------------------------------------------------------- simulados


@router.get("/simulados")
def simulados(request: Request, db: Db, conta: AlunoWeb):
    lista = _meus_editais(db, conta)
    todos = simulado.listar(db, conta)
    regras = {e.id: editais.normalizar_regras_simulado(e.regras_simulado) for e in lista}
    return render(
        request,
        "simulados.html",
        editais=lista,
        regras=regras,
        em_andamento=[s for s in todos if s.status == "em_andamento"],
        concluidos=[s for s in todos if s.status != "em_andamento"],
    )


@router.post("/simulados", dependencies=[Csrf])
def simulado_iniciar(db: Db, conta: AlunoWeb, edital_id: Annotated[int, Form()]):
    try:
        sessao = simulado.criar(db, conta, edital_id)
    except ErroDominio as e:
        db.rollback()
        return redirecionar("/simulados", e.mensagem)
    return redirecionar(f"/simulados/{sessao.id}")


@router.get("/simulados/{sessao_id}")
def simulado_pagina(request: Request, db: Db, conta: Leitor, sessao_id: int, n: int = 1):
    sessao = simulado.obter(db, conta, sessao_id)
    estado = simulado.sessao_dict(db, sessao, detalhada=False)
    if sessao.status != "em_andamento":
        tentativas = sessoes.tentativas_da_sessao(db, sessao)
        meus_recursos = {r.questao_id: r for r in recursos.listar(db, conta, edital_id=sessao.edital_id)}
        tempo = _tempo(sessao.edital)
        return render(
            request,
            "simulado_resultado.html",
            sessao=sessao,
            estado=estado,
            res=sessao.resultado or {},
            tentativas=tentativas,
            recursos=meus_recursos,
            eh_aluno=sessao.aluno_id == conta.id,
            resumo_tempo=controle_tempo.resumo_de_tentativas(list(tentativas.values()), tempo["alvo_tempo"]),
            alvo_da_questao=controle_tempo.alvo_da_questao,
            **tempo,
        )
    if sessao.aluno_id != conta.id:
        return render(request, "simulado_resultado.html", sessao=sessao, estado=estado, res={}, tentativas={}, recursos={}, eh_aluno=False)
    n = max(1, min(n, len(sessao.itens)))
    tempo = _tempo(sessao.edital)
    decorrido = max(0, int((agora() - sessao.iniciada_em).total_seconds()))
    folga = controle_tempo.ritmo_s(estado["respondidas"], tempo["alvo_tempo"], decorrido)
    return render(
        request,
        "simulado.html",
        sessao=sessao,
        estado=estado,
        item=sessao.itens[n - 1],
        n=n,
        decorrido_s=decorrido,
        ritmo=controle_tempo.texto_ritmo(folga),
        alvo_da_questao=controle_tempo.alvo_da_questao,
        **tempo,
    )


@router.post("/simulados/{sessao_id}/rascunho", dependencies=[Csrf])
async def simulado_rascunho(request: Request, db: Db, conta: AlunoWeb, sessao_id: int):
    """Autosave (HTMX): devolve só o indicador de progresso."""
    f = await request.form()
    try:
        r = simulado.salvar_rascunho(
            db,
            conta,
            sessao_id,
            int(str(f.get("questao_id", "0"))),
            resposta=str(f.get("resposta", "")) or None,
            duvidosa=f.get("duvidosa") == "on",
            comentario=str(f.get("comentario", "")),
            tempo_s=_inteiro_ou_nada(f.get("tempo_s")),
        )
    except Conflito as e:
        if request.headers.get("hx-request") == "true":
            return HTMLResponse(status_code=204, headers={"HX-Redirect": f"/simulados/{sessao_id}"})
        return redirecionar(f"/simulados/{sessao_id}", e.mensagem)
    except Invalido as e:
        db.rollback()
        return HTMLResponse(f'<span class="selo erro">{escape(e.mensagem)}</span>')
    if request.headers.get("hx-request") != "true":
        destino = str(f.get("ir_para", "")) or str(f.get("n", "1"))
        return redirecionar(f"/simulados/{sessao_id}?n={destino}")
    return HTMLResponse(
        f'<span class="selo ok">Salvo</span> <span class="pequeno fraco" data-respondidas="{r["respondidas"]}">'
        f'{r["respondidas"]}/{r["total"]} respondidas</span>'
    )


@router.post("/simulados/{sessao_id}/tempo", dependencies=[Csrf])
async def simulado_tempo(request: Request, db: Db, conta: AlunoWeb, sessao_id: int):
    """Tempo de uma visita, enviado pelo navegador ao sair da página ou escondê-la (§6.14.2)."""
    f = await request.form()
    try:
        simulado.somar_tempo(db, conta, sessao_id, int(str(f.get("questao_id", "0")) or 0), _inteiro_ou_nada(f.get("tempo_s")))
    except ErroDominio:
        db.rollback()
    return Response(status_code=204)


@router.post("/simulados/{sessao_id}/enviar", dependencies=[Csrf])
async def simulado_enviar(request: Request, db: Db, conta: AlunoWeb, sessao_id: int):
    f = await request.form()
    try:
        questao_id = _inteiro_ou_nada(f.get("questao_id"))
        simulado.enviar(db, conta, sessao_id, questao_id=questao_id, tempo_s=_inteiro_ou_nada(f.get("tempo_s")))
    except (Invalido, Conflito) as e:
        db.rollback()
        return redirecionar(f"/simulados/{sessao_id}", e.mensagem)
    return redirecionar(f"/simulados/{sessao_id}", "Simulado enviado.")


# --------------------------------------------------------------------------- recursos


@router.get("/recursos")
def recursos_pagina(request: Request, db: Db, conta: Leitor):
    itens = recursos.listar(db, conta)
    return render(request, "recursos.html", recursos=itens)


@router.post("/recursos", dependencies=[Csrf])
def recurso_abrir(
    db: Db,
    conta: AlunoWeb,
    questao_id: Annotated[int, Form()],
    texto_md: Annotated[str, Form()],
    sessao_id: Annotated[str, Form()] = "",
    voltar: Annotated[str, Form()] = "/recursos",
):
    from app.web.comum import destino_seguro

    try:
        recursos.abrir(db, conta, questao_id, texto_md, int(sessao_id) if sessao_id.isdigit() else None)
        msg = "Recurso aberto. O professor responderá na correção."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(destino_seguro(voltar, "/recursos"), msg)


@router.post("/recursos/{recurso_id}/responder", dependencies=[Csrf])
def recurso_responder(
    db: Db,
    conta: ProfessorWeb,
    recurso_id: int,
    decisao: Annotated[str, Form()],
    resposta_md: Annotated[str, Form()] = "",
    novo_gabarito: Annotated[str, Form()] = "",
):
    try:
        recursos.responder(db, conta, recurso_id, decisao, resposta_md, novo_gabarito=novo_gabarito or None)
        msg = "Recurso respondido."
    except (Invalido, Conflito) as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar("/recursos", msg)


def contexto_inicio_aluno(db, conta) -> dict[str, Any]:
    """Dados da página inicial do aluno ligados ao estudo."""
    lista = _meus_editais(db, conta)
    simulado.expirar_vencidos(db, aluno_id=conta.id)
    abertas = [s for s in sessoes.listar(db, conta, limite=20) if s.status == "em_andamento"]
    return {
        "editais": lista,
        "filas": {e.id: revisao.fila(db, conta.id, e) for e in lista},
        "sessoes_em_andamento": abertas,
        "titulos": {e.id: e.titulo for e in lista},
        "pode": permissoes,
    }
