"""Listas de fixação (SPEC §6.13): livre e tarefa, avisos, reserva, resolução, execuções, edição e arquivo."""
from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db.models import CartaoRevisao, Ciclo, Sessao, SessaoQuestao, Tentativa
from app.services import atividade, ciclos, correcao, editais, listas, questoes, sessoes, simulado
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from tests import fabrica

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    c["qs"] = fabrica.criar_questoes(
        db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"Assertiva {i}") for i in range(6)]
    )
    return c


def _responder(db, c, q, resposta, quando):
    """Uma tentativa avulsa numa sessão aberta montada à mão (sem depender da seleção)."""
    tempo.congelar(quando)
    s = Sessao(aluno_id=c["aluno"].id, edital_id=c["edital"].id, tipo="aberta", parametros={})
    s.itens.append(SessaoQuestao(questao_id=q.id, ordem=1, motivo_selecao="nao_respondida"))
    db.add(s)
    db.flush()
    t = sessoes.responder(db, c["aluno"], s.id, q.id, resposta)
    s.status = "encerrada"
    db.commit()
    return t


def _criar(db, c, qs, titulo="Atos administrativos", **kw):
    lista = listas.criar(db, c["professor"], c["edital"].id, titulo, "Para **fixar**.", [q.id for q in qs], **kw)
    db.commit()
    return lista


def _resolver(db, c, lista, respostas=None):
    sessao = listas.iniciar(db, c["aluno"], lista.id)
    db.commit()
    for item in list(sessao.itens):
        if db.query(Tentativa).filter_by(sessao_id=sessao.id, questao_id=item.questao_id).count():
            continue
        r = (respostas or {}).get(item.questao_id, item.questao.gabarito)
        sessoes.responder(db, c["aluno"], sessao.id, item.questao_id, r)
        db.commit()
    return sessao


# --------------------------------------------------------------------------- criação


def test_lista_livre_avisos_e_validacoes(db, c, nova_conta):
    q = c["qs"]
    _responder(db, c, q[0], "E", T0 - timedelta(hours=2))  # erro recente: cartão na fila
    db.query(CartaoRevisao).filter_by(questao_id=q[0].id).update({"proxima_em": T0 + timedelta(days=3)})
    _responder(db, c, q[1], "C", T0 - timedelta(days=40))  # respondida há muito tempo: sem aviso
    tempo.congelar(T0)
    outra = _criar(db, c, [q[2]], "Outra")

    lista = _criar(db, c, [q[0], q[1], q[2], q[3], q[0]])  # repetição removida, ordem mantida
    assert [i.questao_id for i in lista.itens] == [q[0].id, q[1].id, q[2].id, q[3].id]
    assert [(e.numero, e.status) for e in lista.execucoes] == [(1, "disponivel")]
    av = {a["questao_id"]: {m["tipo"] for m in a["motivos"]} for a in listas.avisos(db, lista)}
    assert av == {q[0].id: {"respondida_recentemente", "na_fila_de_revisao"}, q[2].id: {"em_outra_lista"}}
    assert {a["questao_id"] for a in listas.lista_dict(db, c["professor"], lista, detalhada=True)["avisos"]} == {q[0].id, q[2].id}
    assert "avisos" not in listas.lista_dict(db, c["aluno"], lista, detalhada=True)

    # livre: aparece na hora para o aluno
    assert {x.id for x in listas.a_fazer(db, c["aluno"], c["edital"])} == {lista.id, outra.id}
    afazer = correcao.pendencias_do_aluno(db, c["aluno"])["editais"][0]["listas_a_fazer"]
    assert {x["id"]: (x["tarefa"], x["total_questoes"]) for x in afazer} == {lista.id: (False, 4), outra.id: (False, 1)}

    # validações e permissões
    outro_edital = fabrica.novo_edital(db, c["aluno"])
    fabrica.vincular(db, c["aluno"], c["professor"], outro_edital)
    (estranha,) = fabrica.criar_questoes(db, c["professor"], outro_edital, [fabrica.ce(fabrica.nos_por_codigo(db, outro_edital)["2"])])
    questoes.anular(db, c["professor"], q[5].id, "Gabarito impossível")
    db.commit()
    for ids, trecho in (([estranha.id], "não pertencem"), ([q[5].id], "anuladas"), ([], "de 1 a 200"), (list(range(1, 300)), "de 1 a 200")):
        with pytest.raises(Invalido, match=trecho):
            listas.criar(db, c["professor"], c["edital"].id, "X", "", ids)
        db.rollback()
    with pytest.raises(Invalido):
        listas.criar(db, c["professor"], c["edital"].id, "  ", "", [q[4].id])
    db.rollback()
    for conta in (c["aluno"], nova_conta("professor")[0]):
        with pytest.raises(SemPermissao):
            listas.criar(db, conta, c["edital"].id, "X", "", [q[4].id])
        db.rollback()
        with pytest.raises(SemPermissao):
            listas.listar(db, nova_conta("aluno")[0], c["edital"].id)


def _correcao_em_elaboracao(db, c):
    """Atividade no ciclo 1, fim do ciclo e correção iniciada pelo professor."""
    _responder(db, c, c["qs"][5], "C", T0 + timedelta(hours=1))
    tempo.congelar(T0 + timedelta(days=8))
    ciclos.materializar(db, c["edital"])
    ciclo1 = db.query(Ciclo).filter_by(edital_id=c["edital"].id, numero=1).one()
    cor = correcao.iniciar(db, c["professor"], ciclo1.id)
    db.commit()
    return cor


def test_tarefa_da_correcao_como_as_perguntas_abertas(db, c):
    cor = _correcao_em_elaboracao(db, c)
    tarefa = _criar(db, c, c["qs"][:3], "Tarefa do ciclo 1", correcao_id=cor.id)
    rascunho = _criar(db, c, [c["qs"][3]], "Rascunho", correcao_id=cor.id)

    # invisível ao aluno até a publicação, mas as questões já ficam reservadas
    assert listas.listar(db, c["aluno"], c["edital"].id) == [] and listas.a_fazer(db, c["aluno"], c["edital"]) == []
    with pytest.raises(NaoEncontrado):
        listas.obter(db, c["aluno"], tarefa.id)
    sessao = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50, rng=random.Random(1))
    assert {i.questao_id for i in sessao.itens}.isdisjoint({q.id for q in c["qs"][:4]})
    sessoes.encerrar(db, c["aluno"], sessao.id)
    db.commit()
    assert [x["titulo"] for x in correcao.correcao_dict(db, c["professor"], cor)["listas_de_fixacao"]] == ["Tarefa do ciclo 1", "Rascunho"]

    listas.excluir(db, c["professor"], rascunho.id)  # retirar da correção em elaboração = excluir
    correcao.publicar(db, c["professor"], cor.id, "Bom ciclo.")
    db.commit()

    # publicada: aparece para o aluno, como tarefa; não pode mais ser excluída
    assert listas.obter(db, c["aluno"], tarefa.id).id == tarefa.id
    afazer = correcao.pendencias_do_aluno(db, c["aluno"])["editais"][0]["listas_a_fazer"]
    assert [(x["id"], x["tarefa"]) for x in afazer] == [(tarefa.id, True)]
    assert [x["id"] for x in correcao.correcao_dict(db, c["aluno"], cor)["listas_de_fixacao"]] == [tarefa.id]
    with pytest.raises(Conflito) as e:
        listas.excluir(db, c["professor"], tarefa.id)
    assert e.value.codigo == "correcao_publicada"
    db.rollback()
    with pytest.raises(Conflito):
        listas.criar(db, c["professor"], c["edital"].id, "Tarde demais", "", [c["qs"][4].id], correcao_id=cor.id)
    db.rollback()

    # ciclo 2: a tarefa aparece pendente no pacote; resolvida, entra como concluída, com as tentativas marcadas
    ciclo2 = db.query(Ciclo).filter_by(edital_id=c["edital"].id, numero=2).one()
    pac = correcao.pacote(db, c["professor"], ciclo2.id)["listas_de_fixacao"]
    assert [x["lista_id"] for x in pac["tarefas_pendentes"]] == [tarefa.id] and pac["concluidas_no_ciclo"] == []
    tempo.congelar(T0 + timedelta(days=9))
    _resolver(db, c, tarefa, {c["qs"][0].id: "E"})
    pacote = correcao.pacote(db, c["professor"], ciclo2.id)
    pac = pacote["listas_de_fixacao"]
    assert pac["tarefas_pendentes"] == []
    (feita,) = pac["concluidas_no_ciclo"]
    assert feita["tarefa"] and feita["placar"]["acertos"] == 2 and feita["placar"]["erros"] == 1
    marcadas = [t for g in pacote["tentativas"].values() for t in g if t["lista"]]
    assert len(marcadas) == 3 and {t["lista"]["titulo"] for t in marcadas} == {"Tarefa do ciclo 1"}
    assert {t["sessao_tipo"] for t in marcadas} == {"fixacao"}


# --------------------------------------------------------------------------- resolução e reserva


def test_resolucao_reserva_e_efeitos(db, c):
    q = c["qs"]
    lista = _criar(db, c, [q[2], q[0], q[1]])  # a ordem do professor, não a dos ids
    sessao = listas.iniciar(db, c["aluno"], lista.id)
    db.commit()
    assert sessao.tipo == "fixacao" and [i.questao_id for i in sessao.itens] == [q[2].id, q[0].id, q[1].id]
    assert listas.iniciar(db, c["aluno"], lista.id).id == sessao.id  # sair e voltar
    assert lista.execucoes[0].status == "em_andamento"

    # outras sessões não trazem as questões reservadas nem encerram a sessão da lista
    aberta = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50, rng=random.Random(2))
    assert {i.questao_id for i in aberta.itens} == {q[3].id, q[4].id, q[5].id}
    db.commit()
    assert db.get(Sessao, sessao.id).status == "em_andamento"
    with pytest.raises(Invalido):
        sessoes.continuar(db, c["aluno"], sessao.id)
    with pytest.raises(Invalido):
        sessoes.encerrar(db, c["aluno"], sessao.id)
    db.rollback()

    # gabarito imediato; o erro entra na fila de revisão; a última resposta conclui a lista
    t = sessoes.responder(db, c["aluno"], sessao.id, q[2].id, "E")
    db.commit()
    assert t.resultado == "erro" and t.ciclo_id is not None
    assert db.query(CartaoRevisao).filter_by(questao_id=q[2].id, ativo=True).count() == 1
    for questao in (q[0], q[1]):
        sessoes.responder(db, c["aluno"], sessao.id, questao.id, "C")
        db.commit()
    db.refresh(lista)
    e = lista.execucoes[0]
    assert e.status == "concluida" and e.concluida_em == T0 and db.get(Sessao, sessao.id).status == "encerrada"
    assert listas.placar(db, e) == {"total": 3, "respondidas": 3, "acertos": 2, "erros": 1, "brancos": 0, "anuladas": 0, "pendentes": 0}
    with pytest.raises(Conflito) as err:
        listas.iniciar(db, c["aluno"], lista.id)
    assert err.value.codigo == "lista_concluida"
    db.rollback()
    ativ = atividade.recente(db, c["professor"], c["edital"].id, questao_id=q[2].id)
    assert ativ["tentativas"][0]["lista"] == {"id": lista.id, "titulo": "Atos administrativos"}

    # concluída a lista, a reserva acaba
    nova = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50, rng=random.Random(3))
    assert {q[0].id, q[1].id} <= {i.questao_id for i in nova.itens}


def test_reserva_vale_para_erros_e_simulados(db, c):
    q = c["qs"]
    _responder(db, c, q[0], "E", T0 - timedelta(days=5))  # cartão vencido
    tempo.congelar(T0)
    _criar(db, c, [q[0], q[1]])
    with pytest.raises(Conflito):  # o único cartão vencido está reservado
        sessoes.criar_erros(db, c["aluno"], c["edital"].id, toda_a_fila=True)
    db.rollback()
    editais.atualizar(db, c["aluno"], c["edital"].id, {"regras_simulado": {"total_questoes": 6, "tipos": ["certo_errado"]}})
    db.commit()
    s = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(4))
    assert {i.questao_id for i in s.itens}.isdisjoint({q[0].id, q[1].id})


def test_anulacao_da_ultima_pendencia_conclui_a_lista(db, c):
    qa, qb = c["qs"][:2]
    lista = _criar(db, c, [qa, qb])
    sessao = listas.iniciar(db, c["aluno"], lista.id)
    sessoes.responder(db, c["aluno"], sessao.id, qa.id, "C")
    db.commit()
    assert lista.execucoes[0].status == "em_andamento"
    questoes.anular(db, c["professor"], qb.id, "Enunciado ambíguo")
    db.commit()
    db.refresh(lista)
    assert lista.execucoes[0].status == "concluida"


# --------------------------------------------------------------------------- execuções, edição, arquivo e exclusão


def test_reabertura_edicao_arquivo_e_exclusao(db, c, nova_conta):
    q = c["qs"]
    descartada = _criar(db, c, [q[5]], "Descartada")
    listas.excluir(db, c["professor"], descartada.id)  # antes de começar
    db.commit()

    lista = _criar(db, c, [q[0], q[1]])
    listas.editar(db, c["professor"], lista.id, questoes_ids=[q[1].id, q[0].id, q[2].id], titulo="Atos (revisada)")
    db.commit()
    assert [i.questao_id for i in lista.itens] == [q[1].id, q[0].id, q[2].id]
    with pytest.raises(Conflito) as e:
        listas.reabrir(db, c["professor"], lista.id)
    assert e.value.codigo == "lista_pendente"
    db.rollback()

    _resolver(db, c, lista)
    with pytest.raises(Conflito) as e:
        listas.editar(db, c["professor"], lista.id, questoes_ids=[q[3].id])
    assert e.value.codigo == "lista_comecada"
    db.rollback()
    with pytest.raises(Conflito):
        listas.excluir(db, c["professor"], lista.id)
    db.rollback()
    listas.editar(db, c["professor"], lista.id, descricao_md="Agora com descrição")  # título e descrição: sempre
    db.commit()

    # só o professor reabre; a nova execução não é tarefa e reserva de novo as questões
    with pytest.raises(SemPermissao):
        listas.reabrir(db, c["aluno"], lista.id)
    db.rollback()
    tempo.congelar(T0 + timedelta(days=25))
    nova, dias = listas.reabrir(db, c["professor"], lista.id)
    db.commit()
    assert (nova.numero, nova.status, dias) == (2, "disponivel", 25)
    assert not listas.execucao_dict(db, nova)["tarefa"]
    assert [x.id for x in listas.a_fazer(db, c["aluno"], c["edital"])] == [lista.id]

    # arquivar no meio: execução interrompida, sessão encerrada, respostas mantidas
    sessao = listas.iniciar(db, c["aluno"], lista.id)
    sessoes.responder(db, c["aluno"], sessao.id, q[1].id, "C")
    db.commit()
    listas.editar(db, c["professor"], lista.id, arquivada=True)
    db.commit()
    db.refresh(lista)
    assert lista.execucoes[-1].status == "interrompida" and db.get(Sessao, sessao.id).status == "encerrada"
    assert db.query(Tentativa).filter_by(sessao_id=sessao.id).count() == 1
    assert listas.a_fazer(db, c["aluno"], c["edital"]) == [] and listas.situacao(lista) == "arquivada"
    with pytest.raises(Conflito):
        listas.iniciar(db, c["aluno"], lista.id)
    db.rollback()
    with pytest.raises(Conflito):
        listas.reabrir(db, c["professor"], lista.id)
    db.rollback()
    listas.editar(db, c["professor"], lista.id, arquivada=False)
    db.commit()
    assert listas.situacao(lista) == "interrompida"
    terceira, dias = listas.reabrir(db, c["professor"], lista.id)
    assert terceira.numero == 3 and dias is None

    # troca de professor: o novo herda as listas; o anterior perde o acesso
    novo, _ = nova_conta("professor")
    fabrica.vincular(db, c["aluno"], novo, c["edital"])
    assert listas.editar(db, novo, lista.id, titulo="Do novo professor").titulo == "Do novo professor"
    with pytest.raises(SemPermissao):
        listas.obter(db, c["professor"], lista.id)
