"""Listas de fixação (SPEC §6.13).

Lista ordenada de questões do banco do edital que o professor vinculado monta para o aluno. Livre
(aparece na hora) ou tarefa de uma correção (aparece com a publicação, como as perguntas abertas).
É resolvida como uma sessão aberta do tipo `fixacao`; cada liberação é uma execução, e só o
professor reabre uma lista concluída.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    CartaoRevisao,
    Ciclo,
    Conta,
    Correcao,
    Edital,
    ExecucaoLista,
    ListaFixacao,
    ListaFixacaoQuestao,
    Questao,
    Sessao,
    SessaoQuestao,
    Tentativa,
)
from app.services import permissoes, questoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora, como_utc

LIMITE_QUESTOES = 200
LIMITE_DESCRICAO = 20_000
DIAS_RESPONDIDA_RECENTE = 30  # aviso ao professor (§6.13.6)
PENDENTES = ("disponivel", "em_andamento")


# --------------------------------------------------------------------------- acesso


def visivel_ao_aluno(lista: ListaFixacao) -> bool:
    """Livre: sempre. Tarefa: só depois de publicada a correção."""
    return lista.correcao_id is None or (lista.correcao is not None and lista.correcao.status == "publicada")


def _edital_do_professor(db: Session, professor: Conta, edital_id: int) -> Edital:
    edital = permissoes.obter_edital(db, professor, edital_id)
    if not permissoes.eh_professor_vinculado(professor, edital):
        raise SemPermissao("Apenas o professor vinculado ao edital gerencia as listas de fixação")
    return edital


def obter(db: Session, conta: Conta, lista_id: int) -> ListaFixacao:
    """Aluno dono (só listas visíveis) ou professor vinculado."""
    lista = db.get(ListaFixacao, lista_id)
    if lista is None:
        raise NaoEncontrado("Lista de fixação não encontrada")
    edital = permissoes.obter_edital(db, conta, lista.edital_id)
    if permissoes.eh_professor_vinculado(conta, edital):
        return lista
    if permissoes.eh_dono(conta, edital) and visivel_ao_aluno(lista):
        return lista
    if permissoes.eh_dono(conta, edital):
        raise NaoEncontrado("Lista de fixação não encontrada")
    raise SemPermissao("As listas de fixação são privadas entre o aluno dono e o professor vinculado")


def _do_professor(db: Session, professor: Conta, lista_id: int) -> ListaFixacao:
    lista = obter(db, professor, lista_id)
    if not permissoes.eh_professor_vinculado(professor, lista.edital):
        raise SemPermissao("Apenas o professor vinculado ao edital gerencia as listas de fixação")
    return lista


def execucao_pendente(lista: ListaFixacao) -> ExecucaoLista | None:
    return next((e for e in lista.execucoes if e.status in PENDENTES), None)


def comecada(lista: ListaFixacao) -> bool:
    """O aluno já abriu alguma execução: questões e ordem não mudam mais."""
    return any(e.sessao_id is not None for e in lista.execucoes)


def lista_da_sessao(db: Session, sessao: Sessao) -> ListaFixacao | None:
    if sessao.tipo != "fixacao":
        return None
    execucao = db.scalar(select(ExecucaoLista).where(ExecucaoLista.sessao_id == sessao.id))
    return execucao.lista if execucao else None


# --------------------------------------------------------------------------- validação


def _titulo(valor: Any) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise Invalido("Informe o título da lista")
    return valor.strip()[:255]


def _descricao(valor: Any) -> str:
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise Invalido("descricao_md deve ser texto")
    if len(valor) > LIMITE_DESCRICAO:
        raise Invalido(f"A descrição passa de {LIMITE_DESCRICAO} caracteres")
    return valor.strip()


def _questoes(db: Session, edital: Edital, valor: Any) -> list[Questao]:
    if not isinstance(valor, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in valor):
        raise Invalido("questoes deve ser uma lista de ids de questões")
    ids = list(dict.fromkeys(valor))  # sem repetição, na ordem dada
    if not 1 <= len(ids) <= LIMITE_QUESTOES:
        raise Invalido(f"A lista deve ter de 1 a {LIMITE_QUESTOES} questões")
    achadas = {q.id: q for q in db.scalars(select(Questao).where(Questao.id.in_(ids)))}
    fora = [i for i in ids if i not in achadas or achadas[i].edital_id != edital.id]
    if fora:
        raise Invalido(f"Questões que não pertencem a este edital: {fora}")
    anuladas = [i for i in ids if achadas[i].anulada]
    if anuladas:
        raise Invalido(f"Questões anuladas não entram em listas: {anuladas}")
    return [achadas[i] for i in ids]


def _correcao_em_elaboracao(db: Session, edital: Edital, correcao_id: Any) -> Correcao:
    correcao = db.get(Correcao, correcao_id) if isinstance(correcao_id, int) and not isinstance(correcao_id, bool) else None
    if correcao is None or correcao.ciclo.edital_id != edital.id:
        raise NaoEncontrado("Correção não encontrada neste edital")
    if correcao.status != "em_elaboracao":
        raise Conflito("Esta correção já foi publicada; crie uma lista livre", "correcao_publicada")
    return correcao


def _substituir_questoes(db: Session, lista: ListaFixacao, novas: list[Questao]) -> None:
    if lista.itens:
        lista.itens.clear()
        db.flush()  # remove as antigas antes de inserir (mesma chave primária)
    for ordem, q in enumerate(novas, start=1):
        lista.itens.append(ListaFixacaoQuestao(questao_id=q.id, ordem=ordem))


# --------------------------------------------------------------------------- avisos ao professor


def avisos(db: Session, lista: ListaFixacao) -> list[dict[str, Any]]:
    """Por questão: respondida recentemente, na fila de revisão sem vencer, ou já em outra lista pendente.
    Não impedem nada: o professor decide (§6.13.6)."""
    edital = lista.edital
    ids = [i.questao_id for i in lista.itens]
    if not ids:
        return []
    momento = agora()
    limite = momento - timedelta(days=DIAS_RESPONDIDA_RECENTE)
    ultimas: dict[int, Tentativa] = {}
    for t in db.scalars(
        select(Tentativa)
        .where(Tentativa.aluno_id == edital.aluno_id, Tentativa.questao_id.in_(ids))
        .order_by(Tentativa.respondida_em.desc(), Tentativa.id.desc())
    ):
        ultimas.setdefault(t.questao_id, t)
    cartoes = {
        c.questao_id: c
        for c in db.scalars(
            select(CartaoRevisao).where(
                CartaoRevisao.aluno_id == edital.aluno_id, CartaoRevisao.questao_id.in_(ids), CartaoRevisao.ativo.is_(True)
            )
        )
    }
    outras: dict[int, list[ListaFixacao]] = {}
    for item, outra in db.execute(
        select(ListaFixacaoQuestao, ListaFixacao)
        .join(ListaFixacao, ListaFixacao.id == ListaFixacaoQuestao.lista_id)
        .join(ExecucaoLista, ExecucaoLista.lista_id == ListaFixacao.id)
        .where(
            ListaFixacaoQuestao.questao_id.in_(ids),
            ListaFixacao.id != lista.id,
            ListaFixacao.edital_id == edital.id,
            ListaFixacao.arquivada.is_(False),
            ExecucaoLista.status.in_(PENDENTES),
        )
    ):
        outras.setdefault(item.questao_id, []).append(outra)

    resultado = []
    for qid in ids:
        motivos = []
        t = ultimas.get(qid)
        if t is not None and como_utc(t.respondida_em) >= limite:
            motivos.append(
                {
                    "tipo": "respondida_recentemente",
                    "respondida_em": t.respondida_em,
                    "resultado": t.resultado,
                    "mensagem": f"O aluno respondeu esta questão há {(momento - como_utc(t.respondida_em)).days} dia(s) ({t.resultado}).",
                }
            )
        c = cartoes.get(qid)
        if c is not None and como_utc(c.proxima_em) > momento:
            motivos.append(
                {
                    "tipo": "na_fila_de_revisao",
                    "proxima_revisao_em": c.proxima_em,
                    "mensagem": "Está na fila de revisão e a revisão ainda não venceu.",
                }
            )
        for outra in outras.get(qid, []):
            motivos.append(
                {"tipo": "em_outra_lista", "lista_id": outra.id, "mensagem": f"Já está na lista pendente “{outra.titulo}”."}
            )
        if motivos:
            resultado.append({"questao_id": qid, "motivos": motivos})
    return resultado


# --------------------------------------------------------------------------- operações do professor


def criar(
    db: Session,
    professor: Conta,
    edital_id: int,
    titulo: Any,
    descricao_md: Any,
    questoes_ids: Any,
    correcao_id: Any = None,
) -> ListaFixacao:
    """Livre (sem `correcao_id`) ou tarefa de uma correção em elaboração. Nasce com a execução nº 1."""
    edital = _edital_do_professor(db, professor, edital_id)
    if edital.arquivado:
        raise Invalido("Edital arquivado: reative-o antes de criar listas", "edital_arquivado")
    correcao = _correcao_em_elaboracao(db, edital, correcao_id) if correcao_id is not None else None
    lista = ListaFixacao(
        edital_id=edital.id,
        professor_id=professor.id,
        titulo=_titulo(titulo),
        descricao_md=_descricao(descricao_md),
        correcao_id=correcao.id if correcao else None,
    )
    _substituir_questoes(db, lista, _questoes(db, edital, questoes_ids))
    lista.execucoes.append(ExecucaoLista(numero=1, status="disponivel", liberada_por=professor.id))
    db.add(lista)
    db.flush()
    return lista


def _interromper(db: Session, execucao: ExecucaoLista) -> None:
    momento = agora()
    sessao = db.get(Sessao, execucao.sessao_id) if execucao.sessao_id else None
    if sessao is not None and sessao.status == "em_andamento":
        sessao.status, sessao.encerrada_em = "encerrada", momento
    execucao.status = "interrompida"


def editar(
    db: Session,
    professor: Conta,
    lista_id: int,
    *,
    titulo: Any = None,
    descricao_md: Any = None,
    questoes_ids: Any = None,
    arquivada: Any = None,
) -> ListaFixacao:
    """Título e descrição sempre; questões e ordem só até o aluno começar; arquivar a qualquer momento."""
    lista = _do_professor(db, professor, lista_id)
    if titulo is not None:
        lista.titulo = _titulo(titulo)
    if descricao_md is not None:
        lista.descricao_md = _descricao(descricao_md)
    if questoes_ids is not None:
        if comecada(lista):
            raise Conflito("O aluno já começou esta lista: as questões e a ordem não podem mais mudar", "lista_comecada")
        _substituir_questoes(db, lista, _questoes(db, lista.edital, questoes_ids))
    if arquivada is not None and bool(arquivada) != lista.arquivada:
        if arquivada:
            pendente = execucao_pendente(lista)
            if pendente is not None:
                _interromper(db, pendente)
            lista.arquivada, lista.arquivada_em = True, agora()
        else:
            lista.arquivada, lista.arquivada_em = False, None
    lista.atualizado_em = agora()
    db.flush()
    return lista


def excluir(db: Session, professor: Conta, lista_id: int) -> None:
    """Só antes de o aluno começar. Tarefa, só com a correção em elaboração (depois, arquive)."""
    lista = _do_professor(db, professor, lista_id)
    if comecada(lista):
        raise Conflito("O aluno já começou esta lista: arquive-a em vez de excluir", "lista_comecada")
    if lista.correcao is not None and lista.correcao.status == "publicada":
        raise Conflito("A correção desta tarefa já foi publicada: arquive a lista em vez de excluir", "correcao_publicada")
    db.delete(lista)
    db.flush()


def reabrir(db: Session, professor: Conta, lista_id: int) -> tuple[ExecucaoLista, int | None]:
    """Libera uma nova execução (que não é tarefa). Devolve também há quantos dias a anterior foi concluída."""
    lista = _do_professor(db, professor, lista_id)
    if lista.arquivada:
        raise Conflito("Desarquive a lista antes de reabri-la", "lista_arquivada")
    if lista.edital.arquivado:
        raise Invalido("Edital arquivado: reative-o antes de reabrir listas", "edital_arquivado")
    if execucao_pendente(lista) is not None:
        raise Conflito("A lista já está disponível para o aluno", "lista_pendente")
    ultima = lista.execucoes[-1] if lista.execucoes else None
    dias = None
    if ultima is not None and ultima.concluida_em is not None:
        dias = (agora() - como_utc(ultima.concluida_em)).days
    nova = ExecucaoLista(numero=(ultima.numero if ultima else 0) + 1, status="disponivel", liberada_por=professor.id)
    lista.execucoes.append(nova)
    db.flush()
    return nova, dias


# --------------------------------------------------------------------------- resolução (aluno)


def iniciar(db: Session, aluno: Conta, lista_id: int) -> Sessao:
    """Cria a sessão da execução pendente ou devolve a que está em andamento (sair e voltar)."""
    lista = obter(db, aluno, lista_id)
    permissoes.exigir_dono(aluno, lista.edital)
    if lista.edital.arquivado:
        raise Invalido("Edital arquivado: reative-o para estudar")
    if lista.arquivada:
        raise Conflito("Esta lista foi arquivada pelo professor", "lista_arquivada")
    execucao = execucao_pendente(lista)
    if execucao is None:
        raise Conflito("Esta lista já foi concluída. Para refazê-la, peça ao professor.", "lista_concluida")
    if execucao.sessao is not None:
        return execucao.sessao
    momento = agora()
    sessao = Sessao(
        aluno_id=aluno.id,
        edital_id=lista.edital_id,
        tipo="fixacao",
        parametros={"lista_id": lista.id, "execucao_id": execucao.id},
        iniciada_em=momento,
    )
    for item in lista.itens:
        sessao.itens.append(SessaoQuestao(questao_id=item.questao_id, ordem=item.ordem, motivo_selecao="lista"))
    db.add(sessao)
    db.flush()
    execucao.sessao, execucao.status, execucao.iniciada_em = sessao, "em_andamento", momento
    db.flush()
    return sessao


def apos_resposta(db: Session, sessao: Sessao) -> ExecucaoLista | None:
    """Conclui a execução (e encerra a sessão) quando todas as questões não anuladas têm resposta."""
    if sessao.tipo != "fixacao":
        return None
    execucao = db.scalar(select(ExecucaoLista).where(ExecucaoLista.sessao_id == sessao.id))
    if execucao is None or execucao.status != "em_andamento":
        return execucao
    respondidas = set(db.scalars(select(Tentativa.questao_id).where(Tentativa.sessao_id == sessao.id)))
    if all(i.questao_id in respondidas or i.questao.anulada for i in sessao.itens):
        momento = agora()
        execucao.status, execucao.concluida_em = "concluida", momento
        sessao.status, sessao.encerrada_em = "encerrada", momento
        db.flush()
    return execucao


# --------------------------------------------------------------------------- leitura


def placar(db: Session, execucao: ExecucaoLista) -> dict[str, int]:
    total = len(execucao.lista.itens) if execucao.sessao is None else len(execucao.sessao.itens)
    contagem = {"total": total, "respondidas": 0, "acertos": 0, "erros": 0, "brancos": 0, "anuladas": 0, "pendentes": 0}
    if execucao.sessao_id is None:
        return contagem
    chave = {"acerto": "acertos", "erro": "erros", "branco": "brancos", "anulada": "anuladas", "pendente": "pendentes"}
    for resultado in db.scalars(select(Tentativa.resultado).where(Tentativa.sessao_id == execucao.sessao_id)):
        contagem["respondidas"] += 1
        contagem[chave[resultado]] += 1
    return contagem


def situacao(lista: ListaFixacao) -> str:
    """`a_fazer`, `em_andamento`, `concluida`, `interrompida` ou `arquivada`."""
    if lista.arquivada:
        return "arquivada"
    ultima = lista.execucoes[-1] if lista.execucoes else None
    return {"disponivel": "a_fazer"}.get(ultima.status, ultima.status) if ultima else "a_fazer"


def execucao_dict(db: Session, e: ExecucaoLista) -> dict[str, Any]:
    lista = e.lista
    return {
        "numero": e.numero,
        "status": e.status,
        "tarefa": lista.correcao_id is not None and e.numero == 1,
        "sessao_id": e.sessao_id,
        "iniciada_em": e.iniciada_em,
        "concluida_em": e.concluida_em,
        "placar": placar(db, e),
    }


def lista_dict(db: Session, conta: Conta, lista: ListaFixacao, detalhada: bool = False) -> dict[str, Any]:
    professor = permissoes.eh_professor_vinculado(conta, lista.edital)
    d: dict[str, Any] = {
        "id": lista.id,
        "edital_id": lista.edital_id,
        "titulo": lista.titulo,
        "descricao_md": lista.descricao_md,
        "tarefa": lista.correcao_id is not None,
        "correcao": (
            {"id": lista.correcao_id, "ciclo_numero": lista.correcao.ciclo.numero, "status": lista.correcao.status}
            if lista.correcao is not None
            else None
        ),
        "situacao": situacao(lista),
        "arquivada": lista.arquivada,
        "visivel_ao_aluno": visivel_ao_aluno(lista),
        "comecada": comecada(lista),
        "total_questoes": len(lista.itens),
        "criado_em": lista.criado_em,
        "execucoes": [execucao_dict(db, e) for e in lista.execucoes],
    }
    if detalhada:
        d["questoes"] = [
            {"ordem": i.ordem, "questao": questoes.questao_dict(i.questao, com_gabarito=professor)} for i in lista.itens
        ]
        if professor:
            d["avisos"] = avisos(db, lista)
    return d


def listar(db: Session, conta: Conta, edital_id: int, incluir_arquivadas: bool = True) -> list[ListaFixacao]:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    q = select(ListaFixacao).where(ListaFixacao.edital_id == edital.id).order_by(ListaFixacao.id.desc())
    if not incluir_arquivadas:
        q = q.where(ListaFixacao.arquivada.is_(False))
    itens = list(db.scalars(q))
    if not permissoes.eh_professor_vinculado(conta, edital):
        itens = [x for x in itens if visivel_ao_aluno(x)]
    return itens


def a_fazer(db: Session, aluno: Conta, edital: Edital) -> list[ListaFixacao]:
    """Visíveis, não arquivadas e com execução pendente: o que o aluno tem para resolver."""
    return [x for x in listar(db, aluno, edital.id, incluir_arquivadas=False) if execucao_pendente(x) is not None]


def da_correcao(db: Session, correcao: Correcao) -> list[ListaFixacao]:
    return list(db.scalars(select(ListaFixacao).where(ListaFixacao.correcao_id == correcao.id).order_by(ListaFixacao.id)))


def para_pacote(db: Session, ciclo: Ciclo) -> dict[str, Any]:
    """Tarefas pendentes, execuções concluídas no ciclo (com placar) e execuções em andamento (§8)."""
    listas = list(db.scalars(select(ListaFixacao).where(ListaFixacao.edital_id == ciclo.edital_id).order_by(ListaFixacao.id)))
    tarefas_pendentes, concluidas, em_andamento = [], [], []
    for lista in listas:
        for e in lista.execucoes:
            base = {"lista_id": lista.id, "titulo": lista.titulo, **execucao_dict(db, e)}
            if e.status == "concluida" and e.concluida_em is not None and ciclo.inicio <= e.concluida_em < ciclo.fim:
                concluidas.append(base)
            elif e.status == "em_andamento":
                em_andamento.append(base)
            if (
                base["tarefa"]
                and e.status in PENDENTES
                and not lista.arquivada
                and lista.correcao is not None
                and lista.correcao.status == "publicada"
            ):
                tarefas_pendentes.append({**base, "correcao_ciclo_numero": lista.correcao.ciclo.numero})
    return {"tarefas_pendentes": tarefas_pendentes, "concluidas_no_ciclo": concluidas, "em_andamento": em_andamento}


def origem_das_sessoes(db: Session, sessao_ids: set[int]) -> dict[int, dict[str, Any]]:
    """{sessao_id: {"id", "titulo"}} das sessões de lista, para identificar tentativas feitas em listas."""
    if not sessao_ids:
        return {}
    return {
        e.sessao_id: {"id": e.lista_id, "titulo": e.lista.titulo}
        for e in db.scalars(select(ExecucaoLista).where(ExecucaoLista.sessao_id.in_(sessao_ids)))
    }
