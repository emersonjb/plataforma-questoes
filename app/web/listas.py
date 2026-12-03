"""Web: listas de fixação (SPEC §6.13, §7)."""
from __future__ import annotations

from fastapi import Request

from app.services import editais, listas
from app.services.erros import ErroDominio
from app.web.comum import AlunoWeb, Csrf, Db, Leitor, ProfessorWeb, contagem, destino_seguro, novo_router, redirecionar, render

router = novo_router()


def _editais_da_conta(db, conta):
    filtro = {"aluno_id": conta.id} if conta.papel == "aluno" else {"professor_id": conta.id}
    return editais.listar(db, conta, limite=200, **filtro)[0]


def _render_indice(request: Request, db, conta, grupos, edital=None):
    return render(
        request,
        "listas.html",
        grupos=[(e, [listas.lista_dict(db, conta, x) for x in itens]) for e, itens in grupos],
        edital=edital,
    )


@router.get("/listas")
def indice(request: Request, db: Db, conta: Leitor):
    return _render_indice(request, db, conta, [(e, listas.listar(db, conta, e.id)) for e in _editais_da_conta(db, conta)])


@router.get("/editais/{edital_id}/listas")
def do_edital(request: Request, db: Db, conta: Leitor, edital_id: int):
    edital = editais.obter(db, conta, edital_id)
    return _render_indice(request, db, conta, [(edital, listas.listar(db, conta, edital.id))], edital)


@router.get("/listas/{lista_id}")
def ver(request: Request, db: Db, conta: Leitor, lista_id: int):
    lista = listas.obter(db, conta, lista_id)
    d = listas.lista_dict(db, conta, lista, detalhada=True)
    professor = conta.papel == "professor"
    return render(
        request,
        "lista.html",
        lista=lista,
        d=d,
        professor=professor,
        avisos={a["questao_id"]: a["motivos"] for a in d.get("avisos", [])},
        pode_excluir=professor and not d["comecada"] and not (lista.correcao and lista.correcao.status == "publicada"),
        pode_reabrir=professor and not lista.arquivada and listas.execucao_pendente(lista) is None,
    )


def _voltar(lista_id: int, msg: str | None):
    return redirecionar(f"/listas/{lista_id}", msg)


@router.post("/listas/{lista_id}/iniciar", dependencies=[Csrf])
def iniciar(db: Db, conta: AlunoWeb, lista_id: int):
    try:
        sessao = listas.iniciar(db, conta, lista_id)
    except ErroDominio as e:
        db.rollback()
        return _voltar(lista_id, e.mensagem)
    return redirecionar(f"/sessoes/{sessao.id}")


# --------------------------------------------------------------------------- professor


@router.post("/editais/{edital_id}/listas/nova", dependencies=[Csrf])
async def criar_ou_adicionar(request: Request, db: Db, conta: ProfessorWeb, edital_id: int):
    """A partir do banco de questões: cria uma lista com as marcadas ou as acrescenta a uma lista ainda não começada."""
    f = await request.form()
    marcadas = [int(x) for x in f.getlist("questoes") if str(x).isdigit()]
    voltar = destino_seguro(str(f.get("voltar", "")), f"/editais/{edital_id}/questoes")
    try:
        if f.get("acao") == "adicionar":
            alvo = str(f.get("lista_id", ""))
            lista = listas.obter(db, conta, int(alvo) if alvo.isdigit() else 0)
            atuais = [i.questao_id for i in lista.itens]
            listas.editar(db, conta, lista.id, questoes_ids=atuais + [q for q in marcadas if q not in atuais])
            msg = f"{contagem(len(marcadas), 'questão marcada acrescentada', 'questões marcadas acrescentadas')} à lista."
        else:
            correcao = str(f.get("correcao_id", ""))
            lista = listas.criar(
                db, conta, edital_id, str(f.get("titulo", "")), str(f.get("descricao_md", "")), marcadas,
                int(correcao) if correcao.isdigit() else None,
            )  # fmt: skip
            msg = "Lista criada." + (" Ela aparece para o aluno quando a correção for publicada." if lista.correcao_id else "")
    except ErroDominio as e:
        db.rollback()
        return redirecionar(voltar, e.mensagem)
    return _voltar(lista.id, msg)


@router.post("/listas/{lista_id}/editar", dependencies=[Csrf])
async def editar(request: Request, db: Db, conta: ProfessorWeb, lista_id: int):
    f = await request.form()
    try:
        listas.editar(db, conta, lista_id, titulo=str(f.get("titulo", "")), descricao_md=str(f.get("descricao_md", "")))
        msg = "Lista atualizada."
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return _voltar(lista_id, msg)


@router.post("/listas/{lista_id}/questoes", dependencies=[Csrf])
async def reordenar(request: Request, db: Db, conta: ProfessorWeb, lista_id: int):
    """Remover, subir ou descer uma questão (só antes de o aluno começar)."""
    f = await request.form()
    acao, alvo = str(f.get("acao", "")), int(str(f.get("questao_id", "0")) or 0)
    lista = listas.obter(db, conta, lista_id)
    ids = [i.questao_id for i in lista.itens]
    if alvo in ids:
        pos = ids.index(alvo)
        if acao == "remover":
            ids.pop(pos)
        elif acao == "subir" and pos > 0:
            ids[pos - 1], ids[pos] = ids[pos], ids[pos - 1]
        elif acao == "descer" and pos < len(ids) - 1:
            ids[pos + 1], ids[pos] = ids[pos], ids[pos + 1]
    try:
        listas.editar(db, conta, lista_id, questoes_ids=ids)
        msg = None
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return redirecionar(f"/listas/{lista_id}#questoes", msg)


@router.post("/listas/{lista_id}/arquivar", dependencies=[Csrf])
async def arquivar(request: Request, db: Db, conta: ProfessorWeb, lista_id: int):
    f = await request.form()
    arquivada = f.get("arquivada") == "1"
    listas.editar(db, conta, lista_id, arquivada=arquivada)
    return _voltar(lista_id, "Lista arquivada." if arquivada else "Lista desarquivada. Para liberá-la de novo, reabra.")


@router.post("/listas/{lista_id}/excluir", dependencies=[Csrf])
async def excluir(request: Request, db: Db, conta: ProfessorWeb, lista_id: int):
    f = await request.form()
    lista = listas.obter(db, conta, lista_id)
    voltar = destino_seguro(str(f.get("voltar", "")), f"/editais/{lista.edital_id}/listas")
    try:
        listas.excluir(db, conta, lista_id)
    except ErroDominio as e:
        db.rollback()
        return _voltar(lista_id, e.mensagem)
    return redirecionar(voltar, "Lista excluída.")


@router.post("/listas/{lista_id}/reabrir", dependencies=[Csrf])
def reabrir(db: Db, conta: ProfessorWeb, lista_id: int):
    try:
        _, dias = listas.reabrir(db, conta, lista_id)
        msg = "Lista reaberta para o aluno." + (f" A execução anterior foi concluída há {contagem(dias, 'dia', 'dias')}." if dias is not None else "")
    except ErroDominio as e:
        db.rollback()
        msg = e.mensagem
    return _voltar(lista_id, msg)
