"""Web: resumos, revisões (correções publicadas), fichas, estatísticas e editor de correção."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import Form, Request
from sqlalchemy import select

from app.db.models import Ciclo, Edital, Questao, RespostaAberta, Tentativa
from app.services import ciclos, correcao, editais, estatisticas, fichas, permissoes, recursos, resumos
from app.services.erros import ErroDominio, Invalido
from app.web.comum import AlunoWeb, Csrf, Db, Leitor, ProfessorWeb, erro_de_formulario, novo_router, redirecionar, render
from app.web.editais import _nos_planos

router = novo_router()


def _meus_editais(db, conta):
    filtro = {"aluno_id": conta.id} if conta.papel == "aluno" else {"professor_id": conta.id}
    return editais.listar(db, conta, limite=200, **filtro)[0]


# --------------------------------------------------------------------------- resumos do aluno


@router.get("/resumos")
def resumos_pagina(request: Request, db: Db, conta: AlunoWeb, edital_id: str = ""):
    lista = _meus_editais(db, conta)
    edital = editais.obter(db, conta, int(edital_id)) if edital_id.isdigit() else (lista[0] if len(lista) == 1 else None)
    return render(
        request,
        "resumos.html",
        editais=lista,
        edital=edital,
        nos_planos=_nos_planos(editais.arvore(db, edital, com_contagem=False)) if edital else [],
        resumos=[resumos.resumo_dict(db, conta, r) for r in resumos.listar(db, conta)],
        titulos={e.id: e.titulo for e in lista},
        dados={},
    )


@router.post("/resumos", dependencies=[Csrf])
def resumo_enviar(
    request: Request,
    db: Db,
    conta: AlunoWeb,
    edital_id: Annotated[int, Form()],
    titulo: Annotated[str, Form()] = "",
    conteudo_md: Annotated[str, Form()] = "",
    no_id: Annotated[str, Form()] = "",
):
    try:
        resumos.enviar(db, conta, edital_id, int(no_id) if no_id.isdigit() else 0, titulo, conteudo_md)
    except ErroDominio as e:
        erro = erro_de_formulario(request, e)
        lista = _meus_editais(db, conta)
        edital = editais.obter(db, conta, edital_id)
        return render(
            request,
            "resumos.html",
            400,
            erro=erro,
            editais=lista,
            edital=edital,
            nos_planos=_nos_planos(editais.arvore(db, edital, com_contagem=False)),
            resumos=[resumos.resumo_dict(db, conta, r) for r in resumos.listar(db, conta)],
            titulos={e.id: e.titulo for e in lista},
            dados={"titulo": titulo, "conteudo_md": conteudo_md, "no_id": int(no_id) if no_id.isdigit() else None},
        )
    return redirecionar("/resumos", "Resumo enviado. Ele será avaliado na correção deste ciclo.")


@router.get("/resumos/{resumo_id}")
def resumo_ver(request: Request, db: Db, conta: Leitor, resumo_id: int):
    r = resumos.obter(db, conta, resumo_id)
    return render(request, "resumo.html", r=resumos.resumo_dict(db, conta, r), dono=r.aluno_id == conta.id)


@router.post("/resumos/{resumo_id}", dependencies=[Csrf])
def resumo_editar(
    db: Db, conta: AlunoWeb, resumo_id: int, titulo: Annotated[str, Form()], conteudo_md: Annotated[str, Form()]
):
    try:
        resumos.editar(db, conta, resumo_id, titulo=titulo, conteudo_md=conteudo_md)
        msg = "Resumo atualizado."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(f"/resumos/{resumo_id}", msg)


# --------------------------------------------------------------------------- revisões (aluno)


@router.get("/revisoes")
def revisoes(request: Request, db: Db, conta: AlunoWeb):
    lista = correcao.listar(db, conta)
    pendentes = resumos.perguntas_sem_resposta(db, conta)
    return render(
        request,
        "revisoes.html",
        correcoes=lista,
        titulos={c.id: c.ciclo.edital.titulo for c in lista},
        perguntas_pendentes=pendentes,
    )


def _contexto_correcao(db, conta, c) -> dict[str, Any]:
    d = correcao.correcao_dict(db, conta, c)
    tentativas = {
        t.id: t for t in db.scalars(select(Tentativa).where(Tentativa.id.in_([k["tentativa_id"] for k in d["comentarios"]] or [0])))
    }
    discursivas = {
        t.id: t for t in db.scalars(select(Tentativa).where(Tentativa.id.in_([a["tentativa_id"] for a in d["avaliacoes"]["discursivas"]] or [0])))
    }
    return {"c": c, "d": d, "tentativas": tentativas, "discursivas": discursivas, "edital": c.ciclo.edital}


@router.get("/revisoes/{correcao_id}")
def revisao_ver(request: Request, db: Db, conta: Leitor, correcao_id: int):
    c = correcao.obter(db, conta, correcao_id, marcar_lida=True)
    return render(request, "revisao.html", eh_aluno=conta.papel == "aluno", **_contexto_correcao(db, conta, c))


@router.post("/perguntas/{pergunta_id}/responder", dependencies=[Csrf])
def pergunta_responder(
    db: Db,
    conta: AlunoWeb,
    pergunta_id: int,
    conteudo_md: Annotated[str, Form()] = "",
    voltar: Annotated[str, Form()] = "/revisoes",
):
    from app.web.comum import destino_seguro

    try:
        resumos.responder_pergunta(db, conta, pergunta_id, conteudo_md)
        msg = "Resposta salva. Ela será avaliada na correção deste ciclo."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(destino_seguro(voltar, "/revisoes"), msg)


# --------------------------------------------------------------------------- fichas


@router.get("/fichas")
def fichas_pagina(request: Request, db: Db, conta: AlunoWeb):
    lista = _meus_editais(db, conta)
    return render(
        request,
        "fichas.html",
        geral=fichas.ler_geral(db, conta, conta.id),
        fichas_editais=[(e, fichas.ler_edital(db, conta, e.id)) for e in lista],
    )


@router.post("/alunos/{aluno_id}/ficha", dependencies=[Csrf])
def ficha_geral_salvar(
    db: Db,
    conta: Leitor,
    aluno_id: int,
    conteudo_md: Annotated[str, Form()] = "",
    versao: Annotated[int, Form()] = 0,
    voltar: Annotated[str, Form()] = "/fichas",
):
    from app.web.comum import destino_seguro

    try:
        fichas.escrever_geral(db, conta, aluno_id, conteudo_md, versao, trava=False)  # a pessoa vê o texto inteiro
        msg = "Ficha geral salva."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(destino_seguro(voltar, "/fichas"), msg)


@router.post("/editais/{edital_id}/ficha", dependencies=[Csrf])
def ficha_edital_salvar(
    db: Db, conta: ProfessorWeb, edital_id: int, conteudo_md: Annotated[str, Form()] = "", versao: Annotated[int, Form()] = 0
):
    try:
        fichas.escrever_edital(db, conta, edital_id, conteudo_md, versao, trava=False)
        msg = "Ficha do edital salva."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(f"/editais/{edital_id}/aluno", msg)


# --------------------------------------------------------------------------- histórico das fichas (§6.10.5)


def _ficha_web(db, conta, tipo: str, chave: int) -> dict[str, Any]:
    """Funções, título, quem restaura e para onde voltar, conforme a ficha."""
    if tipo == "geral":
        fichas.ler_geral(db, conta, chave)  # confere o acesso
        return {
            "historico": fichas.historico_geral, "versao": fichas.versao_geral, "restaurar": fichas.restaurar_geral,
            "titulo": "Ficha geral", "base": f"/alunos/{chave}/ficha", "pode_restaurar": True,
            "voltar": "/fichas" if conta.papel == "aluno" else "/",
        }
    edital = editais.obter(db, conta, chave)
    fichas.ler_edital(db, conta, chave)  # confere o acesso
    return {
        "historico": fichas.historico_edital, "versao": fichas.versao_edital, "restaurar": fichas.restaurar_edital,
        "titulo": f"Ficha do edital · {edital.titulo}", "base": f"/editais/{chave}/ficha",
        "pode_restaurar": permissoes.eh_professor_vinculado(conta, edital),
        "voltar": "/fichas" if conta.papel == "aluno" else f"/editais/{chave}/aluno",
    }


def _historico_pagina(request, db, conta, tipo: str, chave: int, voltar: str):
    from app.web.comum import destino_seguro

    f = _ficha_web(db, conta, tipo, chave)
    return render(
        request, "ficha_historico.html", f=f, h=f["historico"](db, conta, chave), voltar=destino_seguro(voltar, f["voltar"])
    )


def _versao_pagina(request, db, conta, tipo: str, chave: int, versao: int, comparar: str, voltar: str):
    from app.web.comum import destino_seguro

    f = _ficha_web(db, conta, tipo, chave)
    v = f["versao"](db, conta, chave, versao)
    diferenca = None
    if comparar:
        anterior = f["versao"](db, conta, chave, versao - 1)
        diferenca = fichas.diferenca(anterior["conteudo_md"], v["conteudo_md"])
    atual = f["historico"](db, conta, chave)["versao_atual"]
    return render(
        request, "ficha_versao.html", f=f, v=v, diferenca=diferenca, versao_atual=atual,
        voltar=destino_seguro(voltar, f["voltar"]),
    )


def _restaurar(db, conta, tipo: str, chave: int, versao: int, versao_lida: int, voltar: str):
    from app.web.comum import destino_seguro

    f = _ficha_web(db, conta, tipo, chave)
    try:
        r = f["restaurar"](db, conta, chave, versao, versao_lida)
        msg = f"Versão {versao} restaurada como versão {r['versao']}."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    destino = destino_seguro(voltar, f["voltar"])
    return redirecionar(f"{f['base']}/historico?{urlencode({'voltar': destino})}", msg)


@router.get("/alunos/{aluno_id}/ficha/historico")
def ficha_geral_historico(request: Request, db: Db, conta: Leitor, aluno_id: int, voltar: str = ""):
    return _historico_pagina(request, db, conta, "geral", aluno_id, voltar)


@router.get("/alunos/{aluno_id}/ficha/versoes/{versao}")
def ficha_geral_versao(request: Request, db: Db, conta: Leitor, aluno_id: int, versao: int, comparar: str = "", voltar: str = ""):
    return _versao_pagina(request, db, conta, "geral", aluno_id, versao, comparar, voltar)


@router.post("/alunos/{aluno_id}/ficha/versoes/{versao}/restaurar", dependencies=[Csrf])
def ficha_geral_restaurar(
    db: Db, conta: Leitor, aluno_id: int, versao: int, versao_lida: Annotated[int, Form()],
    voltar: Annotated[str, Form()] = "",
):
    return _restaurar(db, conta, "geral", aluno_id, versao, versao_lida, voltar)


@router.get("/editais/{edital_id}/ficha/historico")
def ficha_edital_historico(request: Request, db: Db, conta: Leitor, edital_id: int, voltar: str = ""):
    return _historico_pagina(request, db, conta, "edital", edital_id, voltar)


@router.get("/editais/{edital_id}/ficha/versoes/{versao}")
def ficha_edital_versao(request: Request, db: Db, conta: Leitor, edital_id: int, versao: int, comparar: str = "", voltar: str = ""):
    return _versao_pagina(request, db, conta, "edital", edital_id, versao, comparar, voltar)


@router.post("/editais/{edital_id}/ficha/versoes/{versao}/restaurar", dependencies=[Csrf])
def ficha_edital_restaurar(
    db: Db, conta: ProfessorWeb, edital_id: int, versao: int, versao_lida: Annotated[int, Form()],
    voltar: Annotated[str, Form()] = "",
):
    return _restaurar(db, conta, "edital", edital_id, versao, versao_lida, voltar)


# --------------------------------------------------------------------------- estatísticas


@router.get("/estatisticas")
def estatisticas_escolha(request: Request, db: Db, conta: Leitor):
    lista = _meus_editais(db, conta)
    if len(lista) == 1:
        return redirecionar(f"/editais/{lista[0].id}/estatisticas")
    return render(request, "estatisticas_escolha.html", editais=lista)


@router.get("/editais/{edital_id}/estatisticas")
def estatisticas_pagina(
    request: Request,
    db: Db,
    conta: Leitor,
    edital_id: int,
    periodo: str = "",
    de: str = "",
    ate: str = "",
    tentativas: str = "",
    confianca: str = "",
    mostrar: str = "",
    ordem: str = "tema",
    sentido: str = "",
    ordem_tempo: str = "tema",
    sentido_tempo: str = "",
    ordem_quad: str = "tema",
    sentido_quad: str = "",
    dias: str = "",  # nome antigo do filtro de período (links salvos)
):
    edital = editais.obter(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    lista_ciclos = list(reversed(ciclos.listar(db, edital)))
    filtro = estatisticas.resolver_periodo(db, edital, periodo or dias, de, ate)
    tentativas = estatisticas.normalizar_tentativas(tentativas)
    dados = estatisticas.do_edital(db, conta, edital_id, filtro["inicio"], filtro["fim"], tentativas)
    maior_volume = max((d["questoes"] for d in dados["volume_por_dia"]), default=1)
    ids = [r["id"] for r in dados["notas"]["respostas_abertas"]]
    respostas = {r.id: r for r in db.scalars(select(RespostaAberta).where(RespostaAberta.id.in_(ids or [0])))}

    # matriz de confiança: numéricas começam do maior para o menor; "tema", na ordem do edital
    ordem = ordem if ordem in estatisticas.COLUNAS_MATRIZ else "tema"
    padrao = "asc" if ordem == "tema" else "desc"
    sentido = sentido if sentido in ("asc", "desc") else padrao
    percentuais = mostrar == "percentual"
    matriz = estatisticas.ordenar_nos(dados["desempenho"]["nos"], ordem, decrescente=sentido == "desc", percentuais=percentuais)
    mantidos = {"periodo": filtro["periodo"], "tentativas": tentativas, "confianca": "1" if confianca else "", "mostrar": "percentual" if percentuais else ""}
    if filtro["periodo"] == "personalizado":
        mantidos |= {"de": filtro["de"].isoformat() if filtro["de"] else "", "ate": filtro["ate"].isoformat() if filtro["ate"] else ""}

    # tabelas da seção Tempo (§6.14.4): ordenadas como a matriz, cada uma com seus parâmetros
    tabelas_tempo: dict[str, tuple[str, str]] = {}
    tempo_ordenado: dict[str, list] = {}
    for nome, o, sd, colunas in (
        ("tempo", ordem_tempo, sentido_tempo, estatisticas.COLUNAS_TEMPO),
        ("quad", ordem_quad, sentido_quad, estatisticas.COLUNAS_QUADRANTES),
    ):
        o = o if o in colunas else "tema"
        sd = sd if sd in ("asc", "desc") else ("asc" if o == "tema" else "desc")
        tabelas_tempo[nome] = (o, sd)
        if (o, sd) != ("tema", "asc"):
            mantidos |= {f"ordem_{nome}": o, f"sentido_{nome}": sd}
        if dados["tempo"]:
            tempo_ordenado[nome] = estatisticas.ordenar_nos_tempo(dados["tempo"]["nos"], o, sd == "desc", percentuais)
    mantidos = {k: v for k, v in mantidos.items() if v}

    def _link(params: dict[str, str], coluna: str, sentido_: str, ancora: str = "matriz") -> str:
        params = {**params, **({} if (coluna, sentido_) == ("tema", "asc") else {"ordem": coluna, "sentido": sentido_})}
        return ("?" + urlencode(params) if params else "?") + "#" + ancora

    def link_ordem(coluna: str) -> str:
        """Primeiro clique: sentido padrão da coluna; clicar de novo na coluna atual inverte."""
        padrao_col = "asc" if coluna == "tema" else "desc"
        novo = ("desc" if sentido == "asc" else "asc") if coluna == ordem else padrao_col
        return _link(mantidos, coluna, novo)

    def link_modo(modo: str, ancora: str = "matriz") -> str:
        """Quantidade ("") ou percentual, mantendo período, confiança e ordenação."""
        params = {k: v for k, v in mantidos.items() if k != "mostrar"} | ({"mostrar": modo} if modo else {})
        return _link(params, ordem, sentido, ancora)

    def link_ordem_tempo(tabela: str, coluna: str) -> str:
        """Como `link_ordem`, para as tabelas da seção Tempo ("tempo" ou "quad")."""
        o, sd = tabelas_tempo[tabela]
        padrao_col = "asc" if coluna == "tema" else "desc"
        novo = ("desc" if sd == "asc" else "asc") if coluna == o else padrao_col
        params = {k: v for k, v in mantidos.items() if k not in (f"ordem_{tabela}", f"sentido_{tabela}")}
        if (coluna, novo) != ("tema", "asc"):
            params |= {f"ordem_{tabela}": coluna, f"sentido_{tabela}": novo}
        return _link(params, ordem, sentido, "tempo-por-tema" if tabela == "tempo" else "tempo-acerto")

    return render(
        request,
        "estatisticas.html",
        edital=edital,
        e=dados,
        filtro=filtro,
        tentativas=tentativas,
        ciclos_do_edital=lista_ciclos,
        confianca=bool(confianca),
        ordem=ordem,
        sentido=sentido,
        matriz=matriz,
        link_ordem=link_ordem,
        link_modo=link_modo,
        link_ordem_tempo=link_ordem_tempo,
        tabelas_tempo=tabelas_tempo,
        tempo_ordenado=tempo_ordenado,
        percentuais=percentuais,
        mantidos=mantidos,
        um_segundo=timedelta(seconds=1),
        maior_volume=maior_volume,
        respostas_abertas=respostas,
    )


# --------------------------------------------------------------------------- professor: visão do aluno


@router.get("/editais/{edital_id}/aluno")
def visao_do_aluno(request: Request, db: Db, conta: ProfessorWeb, edital_id: int):
    edital = editais.obter(db, conta, edital_id)
    permissoes.exigir_professor_vinculado(conta, edital)
    ciclos.materializar(db, edital)
    recentes = db.scalars(
        select(Tentativa)
        .join(Questao, Questao.id == Tentativa.questao_id)
        .where(
            Tentativa.aluno_id == edital.aluno_id,
            Questao.edital_id == edital.id,
            Tentativa.resultado.in_(("erro", "branco")),
        )
        .order_by(Tentativa.respondida_em.desc(), Tentativa.id.desc())
        .limit(20)
    ).all()
    total, _ = estatisticas.taxas_por_no(db, edital.aluno_id, edital)
    return render(
        request,
        "aluno_visao.html",
        edital=edital,
        total=total,
        erros_recentes=recentes,
        resumos=[resumos.resumo_dict(db, conta, r) for r in resumos.listar(db, conta, edital.id)],
        ciclos=list(reversed(ciclos.listar(db, edital)))[:12],
        correcoes={c.ciclo_id: c for c in correcao.listar(db, conta, edital.id)},
        geral=fichas.ler_geral(db, conta, edital.aluno_id),
        ficha_edital=fichas.ler_edital(db, conta, edital.id),
    )


# --------------------------------------------------------------------------- professor: editor de correção


@router.get("/ciclos/{ciclo_id}/corrigir")
def corrigir(request: Request, db: Db, conta: ProfessorWeb, ciclo_id: int):
    p = correcao.pacote(db, conta, ciclo_id, acertos_convictos_completos=True)
    ciclo = db.get(Ciclo, ciclo_id)
    edital = db.get(Edital, ciclo.edital_id)
    cor = p["correcao"]
    comentados = {k["tentativa_id"]: k for k in (cor["comentarios"] if cor else [])}
    return render(
        request,
        "corrigir.html",
        p=p,
        ciclo=ciclo,
        edital=edital,
        cor=cor,
        comentados=comentados,
        grupos=[
            ("erro_convicto", "Erros convictos"),
            ("erro_duvidoso", "Erros duvidosos"),
            ("acerto_duvidoso", "Acertos duvidosos"),
            ("acerto_convicto", "Acertos convictos"),
        ],
        nos_planos=_nos_planos(editais.arvore(db, edital, com_contagem=False)),
        notas_disc={a["tentativa_id"]: a for a in (cor["avaliacoes"]["discursivas"] if cor else [])},
        notas_resumo={a["id"]: a for a in (cor["avaliacoes"]["resumos"] if cor else [])},
        notas_resposta={a["id"]: a for a in (cor["avaliacoes"]["respostas_abertas"] if cor else [])},
    )


def _voltar(ciclo_id: int, ancora: str, msg: str | None):
    return redirecionar(f"/ciclos/{ciclo_id}/corrigir#{ancora}", msg)


@router.post("/ciclos/{ciclo_id}/corrigir/iniciar", dependencies=[Csrf])
def corrigir_iniciar(db: Db, conta: ProfessorWeb, ciclo_id: int):
    try:
        correcao.iniciar(db, conta, ciclo_id)
        msg = "Correção iniciada. Ela só aparece para o aluno ao ser publicada."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return _voltar(ciclo_id, "topo", msg)


@router.post("/ciclos/{ciclo_id}/corrigir/{acao}", dependencies=[Csrf])
async def corrigir_acao(request: Request, db: Db, conta: ProfessorWeb, ciclo_id: int, acao: str):
    f = await request.form()
    cor = correcao.iniciar(db, conta, ciclo_id)
    ancora, msg = "topo", None
    try:
        if acao == "comentario":
            tid = int(str(f.get("tentativa_id")))
            ancora = f"t{tid}"
            texto = str(f.get("texto_md", ""))
            if texto.strip():
                correcao.adicionar_comentarios(db, conta, cor.id, [{"tentativa_id": tid, "texto_md": texto}])
                msg = "Comentário salvo."
            else:
                existente = next((k for k in cor.comentarios if k.tentativa_id == tid), None)
                if existente:
                    correcao.remover_comentario(db, conta, existente.id)
                    msg = "Comentário removido."
        elif acao == "avaliacao":
            tipo, alvo = str(f.get("tipo")), int(str(f.get("id")))
            ancora = f"{tipo}{alvo}"
            try:
                nota = float(str(f.get("nota", "")).replace(",", "."))
            except ValueError as e:
                raise Invalido("Informe uma nota de 0 a 100") from e
            correcao.avaliar(db, conta, cor.id, [{"tipo": tipo, "id": alvo, "nota": nota, "feedback_md": str(f.get("feedback_md", ""))}])
            msg = "Avaliação salva."
        elif acao == "resumo":
            ancora = "resumos-professor"
            no = str(f.get("no_id", ""))
            perguntas = [p.strip() for p in str(f.get("perguntas", "")).splitlines() if p.strip()]
            correcao.adicionar_resumo_professor(
                db, conta, cor.id, titulo=str(f.get("titulo", "")), conteudo_md=str(f.get("conteudo_md", "")),
                perguntas=perguntas, no_id=int(no) if no.isdigit() else None,
            )  # fmt: skip
            msg = "Resumo adicionado."
        elif acao == "remover-resumo":
            ancora = "resumos-professor"
            correcao.remover_resumo_professor(db, conta, int(str(f.get("resumo_id"))))
            msg = "Resumo removido."
        elif acao == "mensagem":
            cor.mensagem_geral_md = str(f.get("mensagem_geral_md", ""))
            msg = "Mensagem salva."
        elif acao == "publicar":
            correcao.publicar(db, conta, cor.id, str(f.get("mensagem_geral_md", "")) or None)
            return redirecionar(f"/revisoes/{cor.id}", "Correção publicada.")
        else:
            raise Invalido("Ação desconhecida")
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return _voltar(ciclo_id, ancora, msg)


def contexto_inicio_professor(db, conta) -> dict[str, Any]:
    return {"pend": correcao.pendencias(db, conta), "recursos_pendentes": recursos.listar(db, conta, status="pendente")}
