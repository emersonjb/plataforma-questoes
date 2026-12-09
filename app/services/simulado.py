"""Simulados: distribuição por tema, cronômetro no servidor, rascunho e resultado (SPEC §6.4)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conta, Edital, NoEdital, Sessao, SessaoQuestao, Tentativa
from app.services import ciclos, config_global, editais, permissoes, questoes, revisao, selecao, sessoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora

# --------------------------------------------------------------------------- unidades de quota


@dataclass
class Unidade:
    """Parte da árvore que recebe uma quota de questões."""

    no_id: int | None  # None = edital sem temas
    titulo: str
    valor: float  # base da proporção (qtd_questoes_prova ou peso derivado)
    peso: float  # peso de pontuação do nó
    excluir: set[int] = field(default_factory=set)  # subárvores de unidades descendentes (unidade residual)
    residual: bool = False
    quota: int = 0
    obtida: int = 0
    de_complemento: int = 0


def unidades_de_quota(nos: list[NoEdital]) -> list[Unidade]:
    """Define as unidades de quota de uma árvore (SPEC §6.4, passo 1).

    - Nó com valor e sem descendente com valor: unidade cobrindo a sua subárvore.
    - Nó com valor e com descendentes com valor: unidade *residual*, com o seu valor menos a soma dos
      descendentes com valor mais próximos em cada ramo, cobrindo o que não pertence a eles.
      Residual zero ou negativo não gera unidade.
    - Sem nenhum valor na árvore (peso derivado): os temas de primeiro nível dividem a prova por igual.
    Temas `excluido` (e suas subárvores) nunca formam unidade.
    """
    fora = editais.ids_efetivamente_excluidos(nos)
    filhos = editais.mapa_filhos(nos)
    ativos = [n for n in nos if n.id not in fora]
    if not ativos:
        return [Unidade(None, "Todo o edital", 1.0, 1.0)] if not nos else []

    if all(n.qtd_questoes_prova is None for n in ativos):
        return [Unidade(n.id, n.titulo, 1.0, n.peso_pontuacao or 1.0) for n in filhos.get(None, []) if n.id not in fora]

    def com_valor_mais_proximos(no_id: int) -> list[NoEdital]:
        achados: list[NoEdital] = []
        for filho in filhos.get(no_id, []):
            if filho.id in fora:
                continue
            if filho.qtd_questoes_prova is not None:
                achados.append(filho)
            else:
                achados.extend(com_valor_mais_proximos(filho.id))
        return achados

    unidades: list[Unidade] = []

    def visitar(no: NoEdital) -> None:
        if no.id in fora:
            return
        if no.qtd_questoes_prova is not None:
            descendentes = com_valor_mais_proximos(no.id)
            valor = no.qtd_questoes_prova - sum(d.qtd_questoes_prova for d in descendentes)
            if valor > 0:
                unidades.append(
                    Unidade(
                        no.id,
                        no.titulo,
                        float(valor),
                        no.peso_pontuacao or 1.0,
                        excluir={d.id for d in descendentes},
                        residual=bool(descendentes),
                    )
                )
        for filho in filhos.get(no.id, []):
            visitar(filho)

    for raiz in filhos.get(None, []):
        visitar(raiz)
    return unidades


def _maior_resto(valores: list[float], total: int) -> list[int]:
    """Arredonda preservando a soma exata (método do maior resto)."""
    soma = sum(valores)
    if soma <= 0 or total <= 0:
        return [0] * len(valores)
    ideais = [v / soma * total for v in valores]
    inteiros = [int(i) for i in ideais]
    faltam = total - sum(inteiros)
    ordem = sorted(range(len(valores)), key=lambda i: (ideais[i] - inteiros[i], ideais[i]), reverse=True)
    for i in ordem[:faltam]:
        inteiros[i] += 1
    return inteiros


def distribuir_quotas(valores: list[float], total: int, variacao_pct: int, rng: random.Random) -> list[int]:
    """Quota proporcional × fator uniforme em [1−v, 1+v], renormalizada para somar `total` (passos 1–3)."""
    v = max(0, min(100, variacao_pct)) / 100
    variados = [valor * rng.uniform(1 - v, 1 + v) for valor in valores]
    return _maior_resto(variados, total)


# --------------------------------------------------------------------------- criação


def _expirar_se_preciso(db: Session, sessao: Sessao) -> bool:
    if sessao.tipo == "simulado" and sessao.status == "em_andamento" and sessao.prazo_em is not None and sessao.prazo_em <= agora():
        _finalizar(db, sessao, sessao.prazo_em, "expirada")
        return True
    return False


def expirar_vencidos(db: Session, edital_id: int | None = None, aluno_id: int | None = None) -> int:
    """Encerra automaticamente, com o que foi salvo, os simulados cujo prazo passou."""
    q = select(Sessao).where(Sessao.tipo == "simulado", Sessao.status == "em_andamento", Sessao.prazo_em <= agora())
    if edital_id is not None:
        q = q.where(Sessao.edital_id == edital_id)
    if aluno_id is not None:
        q = q.where(Sessao.aluno_id == aluno_id)
    vencidos = list(db.scalars(q))
    for sessao in vencidos:
        _finalizar(db, sessao, sessao.prazo_em, "expirada")
    return len(vencidos)


def criar(db: Session, aluno: Conta, edital_id: int, rng: random.Random | None = None) -> Sessao:
    edital = permissoes.obter_edital(db, aluno, edital_id)
    permissoes.exigir_dono(aluno, edital)
    if edital.arquivado:
        raise Invalido("Edital arquivado: reative-o para estudar")
    expirar_vencidos(db, edital_id=edital.id)
    em_andamento = db.scalar(
        select(Sessao.id).where(
            Sessao.aluno_id == aluno.id, Sessao.edital_id == edital.id, Sessao.tipo == "simulado", Sessao.status == "em_andamento"
        )
    )
    if em_andamento is not None:
        raise Conflito("Já existe um simulado em andamento neste edital", "simulado_em_andamento")

    rng = rng or random.Random()
    regras = editais.normalizar_regras_simulado(edital.regras_simulado)
    variacao = int(config_global.obter(db, "variacao_simulado_pct"))
    momento = agora()
    nos = editais.nos_do_edital(db, edital.id)
    unidades = unidades_de_quota(nos)
    if not unidades:
        raise Conflito("O edital não tem temas disponíveis para simulado", "sem_questoes")
    quotas = distribuir_quotas([u.valor for u in unidades], regras["total_questoes"], variacao, rng)
    for u, quota in zip(unidades, quotas):
        u.quota = quota

    def candidatas_da(u: Unidade) -> list[int]:
        return selecao.candidatas(
            db,
            edital,
            nos=None if u.no_id is None else [u.no_id],
            tipos=regras["tipos"],
            excluir_subarvores=u.excluir,
            todos_os_nos=nos,
        )

    por_unidade: list[list[tuple[int, str]]] = [[] for _ in unidades]
    escolhidas: set[int] = set()

    def sortear(indice: int, quantidade: int) -> int:
        """Seleção de §6.3.1 dentro da unidade (sem cota de revisão; complemento dentro do nó)."""
        u = unidades[indice]
        sel = selecao.selecionar(
            db, aluno.id, candidatas_da(u), quantidade, ja_na_sessao=escolhidas, momento=momento, rng=rng
        )
        por_unidade[indice].extend(sel.itens)
        escolhidas.update(sel.ids)
        u.obtida += sel.obtida
        u.de_complemento += sel.de_complemento
        return sel.obtida

    for i, u in enumerate(unidades):
        sortear(i, u.quota)

    # Passo 5: a falta de uma unidade é redistribuída às demais, proporcionalmente às quotas.
    esgotadas = {i for i, u in enumerate(unidades) if u.obtida < u.quota}
    falta = regras["total_questoes"] - len(escolhidas)
    while falta > 0:
        abertas = [i for i in range(len(unidades)) if i not in esgotadas]
        if not abertas:
            break
        extras = _maior_resto([max(unidades[i].quota, 1) for i in abertas], falta)
        progresso = 0
        for i, extra in zip(abertas, extras):
            if extra == 0:
                continue
            obtidas = sortear(i, extra)
            progresso += obtidas
            if obtidas < extra:
                esgotadas.add(i)
        falta = regras["total_questoes"] - len(escolhidas)
        if progresso == 0 and not any(i in esgotadas for i in abertas):
            break  # salvaguarda: nenhuma unidade avançou nem se esgotou

    if not escolhidas:
        raise Conflito("Não há questões disponíveis para o simulado com as regras deste edital", "sem_questoes")

    avisos: list[dict[str, Any]] = []
    for u in unidades:
        if u.obtida != u.quota or u.de_complemento:
            avisos.append(
                {
                    "tipo": "distribuicao",
                    "no_id": u.no_id,
                    "titulo": u.titulo,
                    "prevista": u.quota,
                    "obtida": u.obtida,
                    "de_complemento": u.de_complemento,
                }
            )
    if len(escolhidas) < regras["total_questoes"]:
        avisos.append(
            {
                "tipo": "falta_de_questoes",
                "pedida": regras["total_questoes"],
                "obtida": len(escolhidas),
                "de_complemento": sum(u.de_complemento for u in unidades),
                "mensagem": f"O simulado tem {len(escolhidas)} questões em vez de {regras['total_questoes']}: "
                "não há questões suficientes no banco.",
            }
        )

    questao_unidade: dict[str, int] = {}
    sessao = Sessao(
        aluno_id=aluno.id,
        edital_id=edital.id,
        tipo="simulado",
        parametros={},
        avisos=avisos,
        iniciada_em=momento,
        prazo_em=momento + timedelta(minutes=regras["duracao_min"]),
    )
    sessao.edital = edital
    ordem = 0
    for indice, itens in enumerate(por_unidade):
        for questao_id, motivo in itens:
            ordem += 1
            questao_unidade[str(questao_id)] = indice
            sessao.itens.append(
                SessaoQuestao(questao_id=questao_id, ordem=ordem, motivo_selecao=motivo, no_id=unidades[indice].no_id)
            )
    sessao.regras_snapshot = {
        **regras,
        "variacao_simulado_pct": variacao,
        "unidades": [
            {
                "no_id": u.no_id,
                "titulo": u.titulo,
                "peso": u.peso,
                "residual": u.residual,
                "prevista": u.quota,
                "obtida": u.obtida,
                "de_complemento": u.de_complemento,
            }
            for u in unidades
        ],
        "questao_unidade": questao_unidade,
    }
    db.add(sessao)
    db.flush()
    return sessao


# --------------------------------------------------------------------------- execução


def _do_aluno(db: Session, aluno: Conta, sessao_id: int) -> Sessao:
    sessao = db.get(Sessao, sessao_id)
    if sessao is None or sessao.tipo != "simulado":
        raise NaoEncontrado("Simulado não encontrado")
    if aluno.papel != "aluno" or sessao.aluno_id != aluno.id:
        raise SemPermissao("Simulado de outro aluno")
    return sessao


def _exigir_em_andamento(db: Session, sessao: Sessao) -> None:
    if _expirar_se_preciso(db, sessao):
        db.commit()  # o encerramento automático vale mesmo que a requisição atual falhe
        raise Conflito("O tempo do simulado terminou; ele foi encerrado com o que estava salvo", "simulado_expirado")
    if sessao.status != "em_andamento":
        raise Conflito("O simulado já foi enviado", "sessao_encerrada")


def salvar_rascunho(
    db: Session,
    aluno: Conta,
    sessao_id: int,
    questao_id: int,
    *,
    resposta: Any = None,
    duvidosa: bool = False,
    comentario: str | None = None,
    tempo_s: Any = None,
) -> dict[str, Any]:
    """Salvamento progressivo: resposta, duvidosa e comentário ficam editáveis até o envio final.
    `tempo_s`: segundos na questão desde o último envio de tempo, somados ao dela (§6.14.2)."""
    sessao = _do_aluno(db, aluno, sessao_id)
    _exigir_em_andamento(db, sessao)
    item = next((i for i in sessao.itens if i.questao_id == questao_id), None)
    if item is None:
        raise NaoEncontrado("Esta questão não faz parte do simulado")
    _somar_ao_item(sessao, item, tempo_s)
    normalizada = sessoes.normalizar_resposta(item.questao, resposta, permitir_branco=True)
    item.rascunho_resposta = None if normalizada == "branco" else normalizada
    item.rascunho_duvidosa = bool(duvidosa)
    item.rascunho_comentario = (comentario or "").strip() or None
    db.flush()
    return {
        "questao_id": questao_id,
        "resposta": item.rascunho_resposta,
        "duvidosa": item.rascunho_duvidosa,
        "comentario": item.rascunho_comentario,
        "respondidas": sum(1 for i in sessao.itens if i.rascunho_resposta is not None),
        "total": len(sessao.itens),
        "restante_s": max(0, int((sessao.prazo_em - agora()).total_seconds())),
    }


def _tempo_valido(tempo_s: Any) -> int | None:
    if isinstance(tempo_s, bool) or not isinstance(tempo_s, int) or tempo_s <= 0:
        return None
    return tempo_s


def _somar_ao_item(sessao: Sessao, item: SessaoQuestao, tempo_s: Any) -> None:
    """Soma o tempo de uma visita à questão. Nenhuma visita passa da duração do simulado."""
    tempo_s = _tempo_valido(tempo_s)
    if tempo_s is None:
        return
    teto = int((sessao.prazo_em - sessao.iniciada_em).total_seconds()) if sessao.prazo_em else tempo_s
    item.rascunho_tempo_s = (item.rascunho_tempo_s or 0) + min(tempo_s, max(teto, 0))


def somar_tempo(db: Session, aluno: Conta, sessao_id: int, questao_id: int, tempo_s: Any) -> bool:
    """Tempo de uma visita enviado ao sair da página (§6.14.2). Simulado já encerrado ou expirado:
    ignora em silêncio (o envio chega depois, por exemplo quando o tempo acabou). True se somou."""
    sessao = _do_aluno(db, aluno, sessao_id)
    if _expirar_se_preciso(db, sessao) or sessao.status != "em_andamento":
        return False
    item = next((i for i in sessao.itens if i.questao_id == questao_id), None)
    if item is None:
        raise NaoEncontrado("Esta questão não faz parte do simulado")
    antes = item.rascunho_tempo_s
    _somar_ao_item(sessao, item, tempo_s)
    db.flush()
    return item.rascunho_tempo_s != antes


def enviar(db: Session, aluno: Conta, sessao_id: int, questao_id: int | None = None, tempo_s: Any = None) -> Sessao:
    """Envio final: consolida as tentativas e calcula o resultado. `questao_id` e `tempo_s`: o tempo
    da questão que estava na tela, somado antes de consolidar."""
    sessao = _do_aluno(db, aluno, sessao_id)
    _exigir_em_andamento(db, sessao)
    if questao_id is not None:
        item = next((i for i in sessao.itens if i.questao_id == questao_id), None)
        if item is not None:
            _somar_ao_item(sessao, item, tempo_s)
    regras = sessao.regras_snapshot or {}
    em_branco = sum(1 for i in sessao.itens if i.rascunho_resposta is None)
    if em_branco and not regras.get("permitir_branco", True):
        raise Invalido(f"Este simulado não permite respostas em branco: faltam {em_branco} questão(ões)", "branco_nao_permitido")
    _finalizar(db, sessao, agora(), "encerrada")
    return sessao


def _finalizar(db: Session, sessao: Sessao, momento: datetime, status: str) -> None:
    edital = sessao.edital
    # Marca como encerrado antes de consultar os ciclos: a materialização varre simulados vencidos.
    sessao.status, sessao.encerrada_em = status, momento
    db.flush()
    ciclo = ciclos.ciclo_para(db, edital, momento)
    agendador = revisao.criar_agendador(db)
    for item in sessao.itens:
        questao = item.questao
        resposta = item.rascunho_resposta if item.rascunho_resposta is not None else "branco"
        db.add(
            Tentativa(
                aluno_id=sessao.aluno_id,
                questao_id=questao.id,
                sessao_id=sessao.id,
                resposta=resposta,
                duvidosa=item.rascunho_duvidosa,
                comentario_aluno=item.rascunho_comentario,
                respondida_em=momento,  # no simulado: momento do envio final
                tempo_gasto_s=item.rascunho_tempo_s,  # soma das visitas; nunca aberta = sem medida
                resultado=sessoes.calcular_resultado(questao, resposta, None, edital.limiar_acerto_discursiva),
                ciclo_id=ciclo.id,
            )
        )
    db.flush()
    for item in sessao.itens:  # alimenta o FSRS como qualquer tentativa (branco conta como erro)
        revisao.reconstruir_cartao(db, sessao.aluno_id, item.questao, agendador)
    recalcular_resultado(db, sessao)


# --------------------------------------------------------------------------- resultado


def recalcular_resultado(db: Session, sessao: Sessao) -> dict[str, Any]:
    """Resultado derivado das tentativas e das regras congeladas no início; refeito após
    alteração de gabarito ou anulação."""
    regras = sessao.regras_snapshot or {}
    pontuacao = regras.get("pontuacao", {"acerto": 1, "erro": 0, "branco": 0})
    unidades = regras.get("unidades", [])
    questao_unidade = regras.get("questao_unidade", {})
    usar_peso = regras.get("usar_peso_pontuacao_dos_nos", True)
    anulada_pontua = regras.get("anulada_pontua", True)
    tentativas = sessoes.tentativas_da_sessao(db, sessao)

    def vazio() -> dict[str, Any]:
        return {"questoes": 0, "acertos": 0, "erros": 0, "brancos": 0, "anuladas": 0, "pendentes": 0, "pontos": 0.0, "pontos_max": 0.0}

    total = vazio()
    por_no = [{"no_id": u["no_id"], "titulo": u["titulo"], "peso": u["peso"], **vazio()} for u in unidades]
    chave = {"acerto": "acertos", "erro": "erros", "branco": "brancos", "anulada": "anuladas", "pendente": "pendentes"}
    for item in sessao.itens:
        t = tentativas.get(item.questao_id)
        if t is None:
            continue
        indice = questao_unidade.get(str(item.questao_id))
        peso = unidades[indice]["peso"] if usar_peso and indice is not None else 1.0
        if t.resultado == "anulada":
            pontos = pontuacao["acerto"] if anulada_pontua else 0
        elif t.resultado == "pendente":
            pontos = 0
        else:
            pontos = pontuacao[t.resultado]
        alvos = [total] + ([por_no[indice]] if indice is not None else [])
        for alvo in alvos:
            alvo["questoes"] += 1
            alvo[chave[t.resultado]] += 1
            alvo["pontos"] += pontos * peso
            alvo["pontos_max"] += pontuacao["acerto"] * peso
    for alvo in [total, *por_no]:
        alvo["pontos"], alvo["pontos_max"] = round(alvo["pontos"], 4), round(alvo["pontos_max"], 4)

    nota_corte = regras.get("nota_corte")
    sessao.resultado = {
        **total,
        "nota_corte": nota_corte,
        "atingiu_corte": None if nota_corte is None else total["pontos"] >= nota_corte,
        "tempo_s": int((sessao.encerrada_em - sessao.iniciada_em).total_seconds()) if sessao.encerrada_em else None,
        "por_no": por_no,
        "calculado_em": agora().isoformat(),
    }
    db.flush()
    return sessao.resultado


# --------------------------------------------------------------------------- leitura


def obter(db: Session, conta: Conta, sessao_id: int) -> Sessao:
    sessao = sessoes.obter(db, conta, sessao_id)
    if sessao.tipo != "simulado":
        raise NaoEncontrado("Simulado não encontrado")
    _expirar_se_preciso(db, sessao)
    return sessao


def sessao_dict(db: Session, sessao: Sessao, detalhada: bool = True) -> dict[str, Any]:
    """Durante o simulado o gabarito fica oculto; após o envio vêm gabarito e resultado."""
    _expirar_se_preciso(db, sessao)
    em_andamento = sessao.status == "em_andamento"
    regras = {k: v for k, v in (sessao.regras_snapshot or {}).items() if k != "questao_unidade"}
    d: dict[str, Any] = {
        "id": sessao.id,
        "tipo": "simulado",
        "edital_id": sessao.edital_id,
        "status": sessao.status,
        "avisos": sessao.avisos,
        "iniciada_em": sessao.iniciada_em,
        "prazo_em": sessao.prazo_em,
        "encerrada_em": sessao.encerrada_em,
        "restante_s": max(0, int((sessao.prazo_em - agora()).total_seconds())) if em_andamento else 0,
        "regras": regras,
        "total": len(sessao.itens),
        "respondidas": sum(1 for i in sessao.itens if i.rascunho_resposta is not None),
        "resultado": None if em_andamento else sessao.resultado,
    }
    if detalhada:
        tentativas = {} if em_andamento else sessoes.tentativas_da_sessao(db, sessao)
        itens = []
        for item in sessao.itens:
            entrada: dict[str, Any] = {
                "ordem": item.ordem,
                "no_id": item.no_id,
                "questao": questoes.questao_dict(item.questao, com_gabarito=not em_andamento, db=db),
            }
            if em_andamento:
                entrada["rascunho"] = {
                    "resposta": item.rascunho_resposta,
                    "duvidosa": item.rascunho_duvidosa,
                    "comentario": item.rascunho_comentario,
                    "tempo_s": item.rascunho_tempo_s,
                }
            else:
                t = tentativas.get(item.questao_id)
                entrada["tentativa"] = sessoes.tentativa_dict(t, com_gabarito=False) if t else None
            itens.append(entrada)
        d["itens"] = itens
    return d


def listar(db: Session, aluno: Conta, edital_id: int | None = None) -> list[Sessao]:
    expirar_vencidos(db, aluno_id=aluno.id)
    q = select(Sessao).where(Sessao.aluno_id == aluno.id, Sessao.tipo == "simulado").order_by(Sessao.id.desc())
    if edital_id is not None:
        q = q.where(Sessao.edital_id == edital_id)
    return list(db.scalars(q))


def historico(db: Session, aluno_id: int, edital: Edital) -> list[dict[str, Any]]:
    """Simulados concluídos do edital, do mais antigo ao mais recente (para estatísticas)."""
    expirar_vencidos(db, edital_id=edital.id)
    sessoes_ = db.scalars(
        select(Sessao)
        .where(Sessao.aluno_id == aluno_id, Sessao.edital_id == edital.id, Sessao.tipo == "simulado", Sessao.status != "em_andamento")
        .order_by(Sessao.encerrada_em, Sessao.id)
    )
    return [
        {"id": s.id, "iniciada_em": s.iniciada_em, "encerrada_em": s.encerrada_em, "status": s.status, "resultado": s.resultado}
        for s in sessoes_
    ]
