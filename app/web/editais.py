"""Web: editais, árvore de temas, configuração e pedidos de ajuda."""
from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import Form, Request

from app.services import controle_tempo, editais, pedidos, permissoes
from app.services.erros import ErroDominio, Invalido
from app.web.comum import AlunoWeb, Csrf, Db, Leitor, ProfessorWeb, contagem, erro_de_formulario, novo_router, redirecionar, render

router = novo_router()

_CODIGO = re.compile(r"^(\d+(?:\.\d+)*)[.)]?\s+(.+)$")


def arvore_de_texto(texto: str) -> list[dict[str, Any]]:
    """Formulário manual simples: um tema por linha; cada 2 espaços (ou tab) de recuo = um nível.
    Um código numérico no início ("1.2 Atos administrativos") vira o `codigo` do tema."""
    raiz: list[dict[str, Any]] = []
    pilha: list[tuple[int, list[dict[str, Any]]]] = [(-1, raiz)]
    for linha in texto.replace("\t", "  ").splitlines():
        if not linha.strip():
            continue
        nivel = (len(linha) - len(linha.lstrip(" "))) // 2
        titulo = linha.strip().lstrip("-*• ").strip()
        m = _CODIGO.match(titulo)
        no: dict[str, Any] = {"titulo": m.group(2) if m else titulo, "codigo": m.group(1) if m else None, "filhos": []}
        while pilha[-1][0] >= nivel:
            pilha.pop()
        pilha[-1][1].append(no)
        pilha.append((nivel, no["filhos"]))
    return raiz


def _inteiro(valor: str, nome: str) -> int:
    try:
        return int(valor)
    except ValueError as e:
        raise Invalido(f"{nome} deve ser um número inteiro") from e


def _decimal(valor: str, nome: str) -> float | None:
    if not valor.strip():
        return None
    try:
        return float(valor.replace(",", "."))
    except ValueError as e:
        raise Invalido(f"{nome} deve ser um número") from e


def _nos_planos(arvore: list[dict[str, Any]], nivel: int = 0) -> list[dict[str, Any]]:
    """Árvore achatada em ordem, com `nivel`, para <select> e listas."""
    plano = []
    for no in arvore:
        plano.append({**no, "nivel": nivel})
        plano.extend(_nos_planos(no["filhos"], nivel + 1))
    return plano


# --------------------------------------------------------------------------- listagens


@router.get("/editais")
def meus_editais(request: Request, db: Db, conta: Leitor, arquivados: bool = False):
    filtro = {"aluno_id": conta.id} if conta.papel == "aluno" else {"professor_id": conta.id}
    itens, _ = editais.listar(db, conta, incluir_arquivados=arquivados, limite=200, **filtro)
    return render(request, "editais.html", editais=itens, arquivados=arquivados)


@router.get("/editais/explorar")
def explorar(request: Request, db: Db, conta: Leitor, busca: str = "", cursor: str | None = None):
    itens, proximo = editais.listar(db, conta, busca=busca, cursor=cursor, limite=30)
    return render(request, "editais_explorar.html", editais=itens, busca=busca, proximo=proximo)


@router.get("/editais/novo")
def novo_form(request: Request, conta: AlunoWeb):
    return render(request, "edital_novo.html", dados={})


@router.post("/editais/novo", dependencies=[Csrf])
def novo(
    request: Request,
    db: Db,
    conta: AlunoWeb,
    titulo: Annotated[str, Form()],
    orgao: Annotated[str, Form()] = "",
    cargo: Annotated[str, Form()] = "",
    banca: Annotated[str, Form()] = "",
    ano: Annotated[str, Form()] = "",
    ciclo_intervalo_dias: Annotated[str, Form()] = "7",
    temas: Annotated[str, Form()] = "",
):
    dados = {
        "titulo": titulo, "orgao": orgao, "cargo": cargo, "banca": banca, "ano": ano,
        "ciclo_intervalo_dias": ciclo_intervalo_dias, "temas": temas,
    }  # fmt: skip
    try:
        edital = editais.criar(
            db,
            conta,
            {
                "titulo": titulo,
                "orgao": orgao.strip() or None,
                "cargo": cargo.strip() or None,
                "banca": banca.strip() or None,
                "ano": _inteiro(ano, "Ano") if ano.strip() else None,
                "ciclo_intervalo_dias": _inteiro(ciclo_intervalo_dias, "Intervalo do ciclo"),
                "arvore": arvore_de_texto(temas),
            },
        )
    except ErroDominio as e:
        return render(request, "edital_novo.html", 400, erro=erro_de_formulario(request, e), dados=dados)
    return redirecionar(f"/editais/{edital.id}", "Edital criado.")


# --------------------------------------------------------------------------- página do edital


def _contexto_edital(db, conta, edital) -> dict[str, Any]:
    arvore = editais.arvore(db, edital)
    pedidos_pendentes = []
    if permissoes.eh_dono(conta, edital):
        pedidos_pendentes = [p for p in pedidos.listar(db, conta, "pendente") if p.edital_id == edital.id]
    return {
        "edital": edital,
        "regras": editais.normalizar_regras_simulado(edital.regras_simulado),
        "arvore": arvore,
        "nos_planos": _nos_planos(arvore),
        "dono": permissoes.eh_dono(conta, edital),
        "vinculado": permissoes.eh_professor_vinculado(conta, edital),
        "pedidos_pendentes": pedidos_pendentes,
        "tipos_questao": editais.TIPOS_QUESTAO,
        "alvo_derivado_s": controle_tempo.alvo_derivado(editais.normalizar_regras_simulado(edital.regras_simulado)),
    }


@router.get("/editais/{edital_id}")
def ver(request: Request, db: Db, conta: Leitor, edital_id: int):
    edital = editais.obter(db, conta, edital_id)
    return render(request, "edital.html", **_contexto_edital(db, conta, edital))


@router.post("/editais/{edital_id}/copiar", dependencies=[Csrf])
def copiar(
    db: Db, conta: AlunoWeb, edital_id: int, ciclo_intervalo_dias: Annotated[str, Form()] = "7"
):
    novo = editais.copiar(db, conta, edital_id, ciclo_intervalo_dias=_inteiro(ciclo_intervalo_dias, "Intervalo do ciclo"))
    return redirecionar(f"/editais/{novo.id}", "Edital copiado. Esta cópia é independente do original.")


@router.post("/editais/{edital_id}/arquivar", dependencies=[Csrf])
def arquivar(db: Db, conta: AlunoWeb, edital_id: int, arquivado: Annotated[str, Form()]):
    editais.atualizar(db, conta, edital_id, {"arquivado": arquivado == "1"})
    return redirecionar(f"/editais/{edital_id}", "Edital arquivado." if arquivado == "1" else "Edital reativado.")


def _tempo_alvo(texto: str) -> int | None:
    """Tempo-alvo digitado como "1:45" (min:s) ou em segundos ("105"); vazio = derivado (§6.14.1)."""
    texto = texto.strip()
    if not texto:
        return None
    try:
        if ":" in texto:
            minutos, segundos = texto.split(":", 1)
            if not minutos.strip().isdigit() or not segundos.strip().isdigit() or int(segundos) > 59:
                raise ValueError
            return int(minutos) * 60 + int(segundos)
        return int(texto)
    except ValueError as e:
        raise Invalido("Tempo-alvo: use minutos e segundos, como 1:45, ou deixe vazio") from e


@router.get("/editais/{edital_id}/config")
def config_form(request: Request, db: Db, conta: AlunoWeb, edital_id: int):
    edital = editais.obter(db, conta, edital_id)
    permissoes.exigir_dono(conta, edital)
    return render(request, "edital_config.html", **_contexto_edital(db, conta, edital))


@router.post("/editais/{edital_id}/config", dependencies=[Csrf])
async def config_salvar(request: Request, db: Db, conta: AlunoWeb, edital_id: int):
    f = await request.form()
    edital = editais.obter(db, conta, edital_id)
    try:
        nota_corte = _decimal(str(f.get("nota_corte", "")), "Nota de corte")
        mudancas = {
            "titulo": f.get("titulo", edital.titulo),
            "orgao": str(f.get("orgao", "")).strip() or None,
            "cargo": str(f.get("cargo", "")).strip() or None,
            "banca": str(f.get("banca", "")).strip() or None,
            "ano": _inteiro(str(f["ano"]), "Ano") if str(f.get("ano", "")).strip() else None,
            "observacoes_aluno_md": f.get("observacoes_aluno_md", ""),
            "ciclo_intervalo_dias": _inteiro(str(f.get("ciclo_intervalo_dias", "")), "Intervalo do ciclo"),
            "pct_revisao_em_sessao": _inteiro(str(f.get("pct_revisao_em_sessao", "")), "% de revisão"),
            "limiar_acerto_discursiva": _inteiro(str(f.get("limiar_acerto_discursiva", "")), "Limiar de acerto"),
            "controle_tempo": f.get("controle_tempo") == "on",
            "tempo_alvo_s": _tempo_alvo(str(f.get("tempo_alvo", ""))),
            "regras_simulado": {
                "duracao_min": _inteiro(str(f.get("duracao_min", "")), "Duração"),
                "total_questoes": _inteiro(str(f.get("total_questoes", "")), "Total de questões"),
                "pontuacao": {
                    "acerto": _decimal(str(f.get("pont_acerto", "")), "Pontos por acerto") or 0,
                    "erro": _decimal(str(f.get("pont_erro", "")), "Pontos por erro") or 0,
                    "branco": _decimal(str(f.get("pont_branco", "")), "Pontos por branco") or 0,
                },
                "permitir_branco": f.get("permitir_branco") == "on",
                "anulada_pontua": f.get("anulada_pontua") == "on",
                "usar_peso_pontuacao_dos_nos": f.get("usar_peso_pontuacao_dos_nos") == "on",
                "nota_corte": nota_corte,
                "tipos": [str(t) for t in f.getlist("tipos")],
            },
        }
        editais.atualizar(db, conta, edital_id, mudancas)
    except ErroDominio as e:
        erro = erro_de_formulario(request, e)
        edital = editais.obter(db, conta, edital_id)
        return render(request, "edital_config.html", 400, erro=erro, **_contexto_edital(db, conta, edital))
    return redirecionar(f"/editais/{edital_id}", "Configuração salva.")


# --------------------------------------------------------------------------- árvore


def _campos_no_form(f) -> dict[str, Any]:
    pai = str(f.get("pai_id", "")).strip()
    return {
        "titulo": f.get("titulo", ""),
        "codigo": str(f.get("codigo", "")).strip() or None,
        "pai_id": int(pai) if pai else None,
        "qtd_questoes_prova": _decimal(str(f.get("qtd_questoes_prova", "")), "Questões na prova"),
        "peso_pontuacao": _decimal(str(f.get("peso_pontuacao", "")), "Peso"),
        "excluido": f.get("excluido") == "on",
    }


@router.post("/editais/{edital_id}/nos", dependencies=[Csrf])
async def criar_no(request: Request, db: Db, conta: Leitor, edital_id: int):
    f = await request.form()
    try:
        editais.criar_no(db, conta, edital_id, _campos_no_form(f))
    except Invalido as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}", e.mensagem)
    return redirecionar(f"/editais/{edital_id}", "Tema adicionado.")


@router.get("/editais/{edital_id}/nos/{no_id}")
def editar_no_form(request: Request, db: Db, conta: Leitor, edital_id: int, no_id: int):
    edital = editais.obter(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    ctx = _contexto_edital(db, conta, edital)
    no = next((n for n in ctx["nos_planos"] if n["id"] == no_id), None)
    if no is None:
        from app.services.erros import NaoEncontrado

        raise NaoEncontrado("Tema não encontrado")
    proibidos = editais.ids_subarvore(editais.nos_do_edital(db, edital.id), [no_id])
    return render(
        request,
        "no_editar.html",
        no=no,
        destinos=[n for n in ctx["nos_planos"] if n["id"] not in proibidos],
        **ctx,
    )


@router.post("/editais/{edital_id}/nos/{no_id}", dependencies=[Csrf])
async def editar_no(request: Request, db: Db, conta: Leitor, edital_id: int, no_id: int):
    f = await request.form()
    try:
        campos = _campos_no_form(f)
        ordem = str(f.get("ordem", "")).strip()
        if ordem:
            campos["ordem"] = _inteiro(ordem, "Ordem")
        editais.atualizar_no(db, conta, edital_id, no_id, campos)
    except Invalido as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}/nos/{no_id}", e.mensagem)
    return redirecionar(f"/editais/{edital_id}", "Tema atualizado.")


@router.post("/editais/{edital_id}/nos/{no_id}/excluir", dependencies=[Csrf])
def excluir_no(
    db: Db,
    conta: Leitor,
    edital_id: int,
    no_id: int,
    reclassificar_para: Annotated[str, Form()] = "",
    confirmar: Annotated[str, Form()] = "",
):
    try:
        r = editais.excluir_no(
            db,
            conta,
            edital_id,
            no_id,
            reclassificar_para=int(reclassificar_para) if reclassificar_para else None,
            confirmar_remocao_classificacao=confirmar == "on",
        )
    except ErroDominio as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}/nos/{no_id}", e.mensagem)
    return redirecionar(f"/editais/{edital_id}", f"{contagem(r['nos_removidos'], 'tema excluído', 'temas excluídos')}.")


# --------------------------------------------------------------------------- pedidos de ajuda


@router.post("/editais/{edital_id}/pedido", dependencies=[Csrf])
def pedir_ajuda(
    db: Db,
    conta: AlunoWeb,
    edital_id: int,
    professor_login: Annotated[str, Form()],
    mensagem: Annotated[str, Form()] = "",
):
    try:
        pedidos.criar(db, conta, edital_id, professor_login=professor_login, mensagem=mensagem)
    except ErroDominio as e:
        db.rollback()
        return redirecionar(f"/editais/{edital_id}", e.mensagem)
    return redirecionar(f"/editais/{edital_id}", "Pedido de ajuda enviado.")


@router.post("/pedidos/{pedido_id}/cancelar", dependencies=[Csrf])
def cancelar_pedido(db: Db, conta: AlunoWeb, pedido_id: int):
    pedido = pedidos.cancelar(db, conta, pedido_id)
    return redirecionar(f"/editais/{pedido.edital_id}", "Pedido cancelado.")


@router.get("/pedidos")
def pedidos_recebidos(request: Request, db: Db, conta: ProfessorWeb):
    return render(request, "pedidos.html", pedidos=pedidos.listar(db, conta))


@router.post("/pedidos/{pedido_id}/responder", dependencies=[Csrf])
def responder_pedido(db: Db, conta: ProfessorWeb, pedido_id: int, acao: Annotated[str, Form()]):
    if acao == "aceitar":
        pedidos.aceitar(db, conta, pedido_id)
        return redirecionar("/pedidos", "Pedido aceito: você agora é o professor deste edital.")
    pedidos.recusar(db, conta, pedido_id)
    return redirecionar("/pedidos", "Pedido recusado.")
