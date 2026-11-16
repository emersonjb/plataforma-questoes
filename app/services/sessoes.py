"""Sessões abertas e de erros, tentativas e gabarito imediato (SPEC §6.3)."""
from __future__ import annotations

import random
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from app.db.models import Conta, Edital, Questao, Sessao, SessaoQuestao, Tentativa
from app.services import ciclos, editais, permissoes, questoes, revisao, selecao
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora

QUANTIDADE_PADRAO = 10
QUANTIDADE_MAX = 200


def calcular_resultado(questao: Questao, resposta: str, nota_discursiva: int | None, limiar_discursiva: int) -> str:
    """Resultado derivado (e recalculável) de uma tentativa."""
    if questao.anulada:
        return "anulada"
    if resposta == "branco":
        return "branco"
    if questao.tipo == "discursiva":
        if nota_discursiva is None:
            return "pendente"
        return "acerto" if nota_discursiva >= limiar_discursiva else "erro"
    return "acerto" if resposta == questao.gabarito else "erro"


def nota_efetiva(db: Session, t: Tentativa) -> int | None:
    """Nota de discursiva que já vale para o resultado: a correção em elaboração ainda não conta."""
    if t.nota_discursiva is None or t.correcao_id is None:
        return t.nota_discursiva
    from app.db.models import Correcao

    correcao = db.get(Correcao, t.correcao_id)
    return t.nota_discursiva if correcao is not None and correcao.status == "publicada" else None


def normalizar_resposta(questao: Questao, resposta: Any, permitir_branco: bool) -> str:
    if resposta is None or (isinstance(resposta, str) and not resposta.strip()):
        if permitir_branco:
            return "branco"
        raise Invalido("Escolha uma resposta")
    resposta = str(resposta)
    if resposta.strip().lower() == "branco" and questao.tipo != "discursiva":
        if permitir_branco:
            return "branco"
        raise Invalido("Esta sessão não aceita resposta em branco")
    if questao.tipo == "discursiva":
        return resposta.strip()
    resposta = resposta.strip().upper()
    validas = {"C", "E"} if questao.tipo == "certo_errado" else {a["letra"] for a in questao.alternativas or []}
    if resposta not in validas:
        raise Invalido(f"Resposta inválida para esta questão: {resposta}")
    return resposta


# --------------------------------------------------------------------------- acesso


def obter(db: Session, conta: Conta, sessao_id: int) -> Sessao:
    """O aluno vê as próprias sessões; o professor vinculado, as do edital."""
    sessao = db.get(Sessao, sessao_id, options=[selectinload(Sessao.itens)])
    if sessao is None:
        raise NaoEncontrado("Sessão não encontrada")
    if conta.papel == "aluno" and sessao.aluno_id == conta.id:
        return sessao
    if permissoes.eh_professor_vinculado(conta, sessao.edital):
        return sessao
    raise SemPermissao("Sessão de outro aluno")


def _do_aluno(db: Session, aluno: Conta, sessao_id: int) -> Sessao:
    sessao = obter(db, aluno, sessao_id)
    if sessao.aluno_id != aluno.id:
        raise SemPermissao("Apenas o aluno responde à própria sessão")
    return sessao


def _edital_do_aluno(db: Session, aluno: Conta, edital_id: int) -> Edital:
    edital = permissoes.obter_edital(db, aluno, edital_id)
    permissoes.exigir_dono(aluno, edital)
    if edital.arquivado:
        raise Invalido("Edital arquivado: reative-o para estudar")
    return edital


def _quantidade(valor: Any, padrao: int | None = QUANTIDADE_PADRAO) -> int | None:
    if valor is None:
        return padrao
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise Invalido("quantidade deve ser um inteiro positivo")
    return min(valor, QUANTIDADE_MAX)


def _nos_validos(db: Session, edital: Edital, nos: Any) -> list[int] | None:
    if not nos:
        return None  # todo o edital
    if not isinstance(nos, list) or any(isinstance(n, bool) or not isinstance(n, int) for n in nos):
        raise Invalido("nos deve ser uma lista de ids de temas")
    existentes = {n.id for n in editais.nos_do_edital(db, edital.id)}
    faltando = sorted(set(nos) - existentes)
    if faltando:
        raise Invalido(f"Temas inexistentes neste edital: {faltando}")
    return list(dict.fromkeys(nos))


def _encerrar_anteriores(db: Session, aluno: Conta, edital: Edital) -> None:
    """Uma sessão comum em andamento por edital: iniciar outra encerra a anterior."""
    db.execute(
        update(Sessao)
        .where(
            Sessao.aluno_id == aluno.id,
            Sessao.edital_id == edital.id,
            Sessao.tipo.in_(("aberta", "erros")),
            Sessao.status == "em_andamento",
        )
        .values(status="encerrada", encerrada_em=agora())
    )


def _acrescentar(db: Session, sessao: Sessao, itens: list[tuple[int, str]]) -> None:
    ordem = max((i.ordem for i in sessao.itens), default=0)
    for questao_id, motivo in itens:
        ordem += 1
        sessao.itens.append(SessaoQuestao(questao_id=questao_id, ordem=ordem, motivo_selecao=motivo))
    db.flush()


def _aviso_de_falta(sel: selecao.Selecao) -> dict[str, Any] | None:
    if sel.obtida >= sel.pedida and sel.de_complemento == 0:
        return None
    partes = []
    if sel.obtida < sel.pedida:
        partes.append(f"Você pediu {sel.pedida} questões, mas só há {sel.obtida} disponíveis nesta seleção.")
    if sel.de_complemento:
        partes.append(
            f"{sel.de_complemento} questão(ões) vieram de complemento: são erros cuja revisão ainda não venceu."
        )
    return {
        "tipo": "falta_de_questoes",
        "pedida": sel.pedida,
        "obtida": sel.obtida,
        "de_complemento": sel.de_complemento,
        "mensagem": " ".join(partes),
    }


# --------------------------------------------------------------------------- sessão aberta


def _lote_aberta(db: Session, sessao: Sessao, quantidade: int, rng: random.Random | None) -> selecao.Selecao:
    edital = sessao.edital
    ids = selecao.candidatas(db, edital, nos=sessao.parametros.get("nos"))
    cota = quantidade * edital.pct_revisao_em_sessao // 100  # teto: "até pct%"
    return selecao.selecionar(
        db,
        sessao.aluno_id,
        ids,
        quantidade,
        ja_na_sessao={i.questao_id for i in sessao.itens},
        cota_revisao=cota,
        momento=agora(),
        rng=rng,
    )


def criar_aberta(
    db: Session,
    aluno: Conta,
    edital_id: int,
    *,
    nos: list[int] | None = None,
    quantidade: int | None = None,
    rng: random.Random | None = None,
) -> Sessao:
    edital = _edital_do_aluno(db, aluno, edital_id)
    quantidade = _quantidade(quantidade)
    nos = _nos_validos(db, edital, nos)
    _encerrar_anteriores(db, aluno, edital)
    sessao = Sessao(aluno_id=aluno.id, edital_id=edital.id, tipo="aberta", parametros={"nos": nos, "quantidade": quantidade})
    sessao.edital = edital
    db.add(sessao)
    db.flush()
    sel = _lote_aberta(db, sessao, quantidade, rng)
    if sel.obtida == 0:
        raise Conflito("Não há questões disponíveis nos temas escolhidos", "sem_questoes")
    _acrescentar(db, sessao, sel.itens)
    aviso = _aviso_de_falta(sel)
    sessao.avisos = [aviso] if aviso else []
    db.flush()
    return sessao


# --------------------------------------------------------------------------- sessão de erros


def _lote_erros(db: Session, sessao: Sessao, quantidade: int | None) -> selecao.Selecao:
    edital = sessao.edital
    nos = sessao.parametros.get("nos")
    todos = editais.nos_do_edital(db, edital.id)
    elegiveis = set(selecao.candidatas(db, edital, nos=nos, todos_os_nos=todos))
    ja = {i.questao_id for i in sessao.itens}
    momento = agora()
    toda_a_fila = bool(sessao.parametros.get("toda_a_fila"))
    sel = selecao.Selecao(pedida=quantidade or 0)
    # Os mais atrasados primeiro (cartoes_do_edital já ordena por proxima_em).
    for cartao in revisao.cartoes_do_edital(db, sessao.aluno_id, edital.id):
        if cartao.questao_id in ja or cartao.questao_id not in elegiveis:
            continue
        vencido = cartao.proxima_em <= momento
        if not vencido and not toda_a_fila:
            continue
        if quantidade is not None and sel.obtida >= quantidade:
            break
        sel.itens.append((cartao.questao_id, "revisao_vencida" if vencido else "antecipada"))
    if quantidade is None:
        sel.pedida = sel.obtida
    return sel


def criar_erros(
    db: Session,
    aluno: Conta,
    edital_id: int,
    *,
    nos: list[int] | None = None,
    toda_a_fila: bool = False,
    quantidade: int | None = None,
) -> Sessao:
    """Padrão: só cartões vencidos. `toda_a_fila` antecipa também os não vencidos."""
    edital = _edital_do_aluno(db, aluno, edital_id)
    quantidade = _quantidade(quantidade, padrao=None)
    nos = _nos_validos(db, edital, nos)
    _encerrar_anteriores(db, aluno, edital)
    sessao = Sessao(
        aluno_id=aluno.id,
        edital_id=edital.id,
        tipo="erros",
        parametros={"nos": nos, "quantidade": quantidade, "toda_a_fila": bool(toda_a_fila)},
    )
    sessao.edital = edital
    db.add(sessao)
    db.flush()
    sel = _lote_erros(db, sessao, quantidade)
    if sel.obtida == 0:
        raise Conflito(
            "Nenhuma revisão vencida nesta seleção." if not toda_a_fila else "A fila de revisão está vazia.",
            "sem_questoes",
        )
    _acrescentar(db, sessao, sel.itens)
    db.flush()
    return sessao


def continuar(
    db: Session, aluno: Conta, sessao_id: int, quantidade: int | None = None, rng: random.Random | None = None
) -> dict[str, Any]:
    """Acrescenta um novo lote à mesma sessão, com as mesmas regras e sem repetir questões."""
    sessao = _do_aluno(db, aluno, sessao_id)
    if sessao.tipo == "simulado":
        raise Invalido("Simulados não podem ser continuados")
    if sessao.tipo == "fixacao":
        raise Invalido("Listas de fixação têm questões definidas pelo professor: não recebem lote novo")
    if sessao.status != "em_andamento":
        raise Conflito("A sessão já foi encerrada", "sessao_encerrada")
    if sessao.tipo == "aberta":
        quantidade = _quantidade(quantidade, padrao=sessao.parametros.get("quantidade") or QUANTIDADE_PADRAO)
        sel = _lote_aberta(db, sessao, quantidade, rng)
    else:
        quantidade = _quantidade(quantidade, padrao=sessao.parametros.get("quantidade"))
        sel = _lote_erros(db, sessao, quantidade)
    _acrescentar(db, sessao, sel.itens)
    aviso = _aviso_de_falta(sel) if sessao.tipo == "aberta" else None
    if sel.obtida == 0:
        aviso = {
            "tipo": "falta_de_questoes", "pedida": sel.pedida, "obtida": 0, "de_complemento": 0,
            "mensagem": "Não há mais questões disponíveis para esta sessão.",
        }  # fmt: skip
    if aviso:
        sessao.avisos = [*sessao.avisos, aviso]
    db.flush()
    return {"acrescentadas": sel.obtida, "aviso": aviso}


# --------------------------------------------------------------------------- respostas


def responder(
    db: Session,
    aluno: Conta,
    sessao_id: int,
    questao_id: int,
    resposta: Any,
    *,
    duvidosa: bool = False,
    comentario: str | None = None,
    tempo_gasto_s: int | None = None,
) -> Tentativa:
    """Grava a tentativa (duvidosa e comentário vêm antes do gabarito) e atualiza a fila de revisão."""
    sessao = _do_aluno(db, aluno, sessao_id)
    if sessao.tipo == "simulado":
        raise Invalido("No simulado as respostas são salvas como rascunho e enviadas ao final")
    if sessao.status != "em_andamento":
        raise Conflito("A sessão já foi encerrada", "sessao_encerrada")
    item = next((i for i in sessao.itens if i.questao_id == questao_id), None)
    if item is None:
        raise NaoEncontrado("Esta questão não faz parte da sessão")
    ja = db.scalar(select(Tentativa.id).where(Tentativa.sessao_id == sessao.id, Tentativa.questao_id == questao_id))
    if ja is not None:
        raise Conflito("Esta questão já foi respondida nesta sessão", "ja_respondida")
    questao = item.questao
    resposta = normalizar_resposta(questao, resposta, permitir_branco=False)
    if tempo_gasto_s is not None and (isinstance(tempo_gasto_s, bool) or not isinstance(tempo_gasto_s, int) or tempo_gasto_s < 0):
        tempo_gasto_s = None
    edital = sessao.edital
    tentativa = Tentativa(
        aluno_id=aluno.id,
        questao_id=questao.id,
        sessao_id=sessao.id,
        resposta=resposta,
        duvidosa=bool(duvidosa),
        comentario_aluno=(comentario or "").strip() or None,
        respondida_em=agora(),
        tempo_gasto_s=tempo_gasto_s,
        resultado=calcular_resultado(questao, resposta, None, edital.limiar_acerto_discursiva),
        ciclo_id=ciclos.ciclo_atual(db, edital).id,
    )
    db.add(tentativa)
    db.flush()
    revisao.reconstruir_cartao(db, aluno.id, questao)
    if sessao.tipo == "fixacao":
        from app.services import listas

        listas.apos_resposta(db, sessao)  # conclui a execução quando a última questão é respondida
    return tentativa


def encerrar(db: Session, aluno: Conta, sessao_id: int) -> Sessao:
    sessao = _do_aluno(db, aluno, sessao_id)
    if sessao.tipo == "simulado":
        raise Invalido("Use o envio final do simulado")
    if sessao.tipo == "fixacao":
        raise Invalido("A lista termina sozinha quando todas as questões forem respondidas; você pode sair e voltar quando quiser")
    if sessao.status == "em_andamento":
        sessao.status, sessao.encerrada_em = "encerrada", agora()
        db.flush()
    return sessao


# --------------------------------------------------------------------------- leitura


def tentativas_da_sessao(db: Session, sessao: Sessao) -> dict[int, Tentativa]:
    return {t.questao_id: t for t in db.scalars(select(Tentativa).where(Tentativa.sessao_id == sessao.id))}


def tentativa_dict(t: Tentativa, com_gabarito: bool = True) -> dict[str, Any]:
    d = {
        "id": t.id,
        "questao_id": t.questao_id,
        "sessao_id": t.sessao_id,
        "resposta": t.resposta,
        "duvidosa": t.duvidosa,
        "comentario_aluno": t.comentario_aluno,
        "respondida_em": t.respondida_em,
        "tempo_gasto_s": t.tempo_gasto_s,
        "resultado": t.resultado,
        "nota_discursiva": t.nota_discursiva,
    }
    if com_gabarito:
        d["gabarito"] = t.questao.gabarito
        d["padrao_resposta_md"] = t.questao.padrao_resposta_md
        d["anulada"] = t.questao.anulada
    return d


def proxima_pendente(sessao: Sessao, respondidas: set[int], depois_da_ordem: int = 0) -> SessaoQuestao | None:
    """Primeira questão sem resposta após `depois_da_ordem` (dando a volta), para o fluxo questão a questão."""
    pendentes = [i for i in sessao.itens if i.questao_id not in respondidas]
    if not pendentes:
        return None
    return next((i for i in pendentes if i.ordem > depois_da_ordem), pendentes[0])


def sessao_dict(db: Session, sessao: Sessao, detalhada: bool = True) -> dict[str, Any]:
    """Estado da sessão. O gabarito só acompanha questões já respondidas (aberta/erros)."""
    tentativas = tentativas_da_sessao(db, sessao)
    d: dict[str, Any] = {
        "id": sessao.id,
        "tipo": sessao.tipo,
        "edital_id": sessao.edital_id,
        "status": sessao.status,
        "parametros": sessao.parametros,
        "avisos": sessao.avisos,
        "iniciada_em": sessao.iniciada_em,
        "encerrada_em": sessao.encerrada_em,
        "total": len(sessao.itens),
        "respondidas": len(tentativas),
        "acertos": sum(1 for t in tentativas.values() if t.resultado == "acerto"),
        "erros": sum(1 for t in tentativas.values() if t.resultado in ("erro", "branco")),
        "anuladas": sum(1 for t in tentativas.values() if t.resultado == "anulada"),
        "pendentes": sum(1 for t in tentativas.values() if t.resultado == "pendente"),
    }
    if detalhada:
        itens = []
        for item in sessao.itens:
            t = tentativas.get(item.questao_id)
            itens.append(
                {
                    "ordem": item.ordem,
                    "motivo_selecao": item.motivo_selecao,
                    "questao": questoes.questao_dict(item.questao, com_gabarito=t is not None, db=db),
                    "tentativa": tentativa_dict(t, com_gabarito=False) if t else None,
                }
            )
        d["itens"] = itens
    return d


def listar(db: Session, aluno: Conta, edital_id: int | None = None, tipo: str | None = None, limite: int = 30) -> list[Sessao]:
    q = select(Sessao).where(Sessao.aluno_id == aluno.id).order_by(Sessao.id.desc()).limit(limite)
    if edital_id is not None:
        q = q.where(Sessao.edital_id == edital_id)
    if tipo:
        q = q.where(Sessao.tipo == tipo)
    return list(db.scalars(q))
