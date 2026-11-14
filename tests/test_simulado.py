from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db.models import CartaoRevisao, Sessao, Tentativa
from app.services import config_global, editais, questoes, recursos, simulado
from app.services.erros import Conflito, Invalido
from tests import fabrica

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


class No:
    """Nó mínimo para testar as unidades de quota sem banco."""

    _seq = 0

    def __init__(self, titulo, pai=None, qtd=None, peso=None, excluido=False):
        No._seq += 1
        self.id, self.titulo, self.pai_id = No._seq, titulo, pai.id if pai else None
        self.qtd_questoes_prova, self.peso_pontuacao, self.excluido = qtd, peso, excluido


def test_unidades_de_quota_com_residual():
    a = No("A", qtd=10)
    a1 = No("A1", a, qtd=4)
    a2 = No("A2", a)  # sem valor: fica na unidade residual de A
    a11 = No("A11", a1)
    b = No("B", qtd=5, peso=2)
    us = simulado.unidades_de_quota([a, a1, a2, a11, b])
    assert [(u.titulo, u.valor, u.residual, u.excluir) for u in us] == [
        ("A", 6.0, True, {a1.id}),
        ("A1", 4.0, False, set()),
        ("B", 5.0, False, set()),
    ]
    assert us[2].peso == 2


def test_unidades_residual_zero_nao_gera_unidade_e_excluidos_ficam_de_fora():
    a = No("A", qtd=6)
    a1 = No("A1", a, qtd=4)
    a2 = No("A2", a, qtd=2)
    b = No("B", qtd=3, excluido=True)
    b1 = No("B1", b, qtd=3)
    c = No("C")
    c1 = No("C1", c, qtd=1)  # valor só no nível mais profundo
    assert [u.titulo for u in simulado.unidades_de_quota([a, a1, a2, b, b1, c, c1])] == ["A1", "A2", "C1"]
    # soma dos filhos maior que o pai: residual negativo também não gera unidade
    p = No("P", qtd=3)
    assert [u.titulo for u in simulado.unidades_de_quota([p, No("P1", p, qtd=5)])] == ["P1"]


def test_unidades_sem_valores_usa_temas_de_primeiro_nivel():
    a, b = No("A"), No("B")
    assert [(u.titulo, u.valor) for u in simulado.unidades_de_quota([a, No("A1", a), b])] == [("A", 1.0), ("B", 1.0)]
    assert [u.titulo for u in simulado.unidades_de_quota([])] == ["Todo o edital"]


def test_distribuicao_soma_exata_e_respeita_variacao():
    valores = [40.0, 30.0, 20.0, 10.0]
    assert simulado.distribuir_quotas(valores, 120, 0, random.Random(1)) == [48, 36, 24, 12]
    vistos = set()
    for semente in range(300):
        quotas = simulado.distribuir_quotas(valores, 120, 15, random.Random(semente))
        assert sum(quotas) == 120
        vistos.add(tuple(quotas))
        # fator em [0.85, 1.15] antes da renormalização: cada quota fica entre base×0.85/1.15 e base×1.15/0.85
        for quota, base in zip(quotas, [48, 36, 24, 12]):
            assert base * 0.85 / 1.15 - 1 <= quota <= base * 1.15 / 0.85 + 1
    assert len(vistos) > 20
    assert sum(simulado.distribuir_quotas([1, 1, 1], 10, 15, random.Random(0))) == 10


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    # Constitucional (6) com 1.1 e 1.2 sem valor; Administrativo (4); Informática excluído
    editais.atualizar(
        db,
        c["aluno"],
        c["edital"].id,
        {"regras_simulado": {"total_questoes": 10, "duracao_min": 60, "pontuacao": {"acerto": 1, "erro": -1, "branco": 0}, "tipos": ["certo_errado"]}},
    )
    db.commit()
    return c


def _banco(db, c, por_no: dict[str, int]):
    criadas = {}
    for codigo, n in por_no.items():
        criadas[codigo] = fabrica.criar_questoes(
            db, c["professor"], c["edital"], [fabrica.ce(c["nos"][codigo], f"{codigo}-{i}") for i in range(n)]
        )
    return criadas


def _sem_variacao(db, nova_conta):
    admin, _ = nova_conta("admin")
    config_global.alterar(db, admin, {"variacao_simulado_pct": 0})
    db.commit()


def test_simulado_segue_a_proporcao_do_edital(db, c, nova_conta):
    _sem_variacao(db, nova_conta)
    banco = _banco(db, c, {"1.1": 10, "1.2": 10, "2": 10, "3": 5})
    fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.me(c["nos"]["2"])])  # tipo fora das regras
    s = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(5))
    db.commit()
    ids_const = {q.id for q in banco["1.1"] + banco["1.2"]}
    ids_adm = {q.id for q in banco["2"]}
    escolhidas = [i.questao_id for i in s.itens]
    assert len(escolhidas) == len(set(escolhidas)) == 10
    assert len(set(escolhidas) & ids_const) == 6 and len(set(escolhidas) & ids_adm) == 4
    assert s.avisos == [] and s.prazo_em == T0 + timedelta(minutes=60)
    assert [u["prevista"] for u in s.regras_snapshot["unidades"]] == [6, 4]
    with pytest.raises(Conflito) as e:
        simulado.criar(db, c["aluno"], c["edital"].id)
    assert e.value.codigo == "simulado_em_andamento"


def test_falta_em_um_no_e_redistribuida_com_aviso(db, c, nova_conta):
    _sem_variacao(db, nova_conta)
    _banco(db, c, {"1.1": 2, "2": 20})
    s = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(1))
    assert len(s.itens) == 10
    (aviso,) = [a for a in s.avisos if a["tipo"] == "distribuicao" and a["titulo"] == "Direito Constitucional"]
    assert (aviso["prevista"], aviso["obtida"]) == (6, 2)
    adm = next(a for a in s.avisos if a["titulo"] == "Direito Administrativo")
    assert (adm["prevista"], adm["obtida"]) == (4, 8)
    db.rollback()

    # banco insuficiente no total: simulado menor, com aviso
    questoes_adm = questoes.listar(db, c["professor"], c["edital"].id, no_id=c["nos"]["2"], limite=200)[0]
    for q in questoes_adm[5:]:
        questoes.anular(db, c["professor"], q.id, "teste")
    db.commit()
    s = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(1))
    assert len(s.itens) == 7 and s.avisos[-1]["tipo"] == "falta_de_questoes" and s.avisos[-1]["obtida"] == 7


def _responder_tudo(db, c, s, acertar: set[int], branco: set[int] = frozenset()):
    for item in s.itens:
        q = item.questao
        if q.id in branco:
            continue
        certa = q.gabarito if q.id in acertar else ("E" if q.gabarito == "C" else "C")
        simulado.salvar_rascunho(db, c["aluno"], s.id, q.id, resposta=certa, duvidosa=q.id not in acertar)
    db.commit()


def test_execucao_rascunho_envio_resultado_e_fsrs(db, c, nova_conta):
    _sem_variacao(db, nova_conta)
    _banco(db, c, {"1.1": 10, "2": 10})
    s = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(2))
    db.commit()
    ids = [i.questao_id for i in s.itens]
    estado = simulado.sessao_dict(db, s)
    assert estado["restante_s"] == 3600 and all("gabarito" not in i["questao"] for i in estado["itens"])
    with pytest.raises(Conflito):  # recurso só após o envio
        recursos.abrir(db, c["aluno"], ids[0], "discordo", sessao_id=s.id)

    # rascunho é editável e pode ser limpo
    r = simulado.salvar_rascunho(db, c["aluno"], s.id, ids[0], resposta="C", duvidosa=True, comentario="hm")
    assert r["respondidas"] == 1
    r = simulado.salvar_rascunho(db, c["aluno"], s.id, ids[0], resposta=None)
    assert r["respondidas"] == 0 and db.query(Tentativa).count() == 0

    acertar, branco = set(ids[:5]), {ids[9]}
    _responder_tudo(db, c, s, acertar, branco)
    tempo.congelar(T0 + timedelta(minutes=40))
    simulado.enviar(db, c["aluno"], s.id)
    db.commit()
    res = s.resultado
    assert (res["acertos"], res["erros"], res["brancos"], res["anuladas"]) == (5, 4, 1, 0)
    assert res["pontos"] == 1.0 and res["pontos_max"] == 10.0 and res["tempo_s"] == 2400
    assert sum(n["questoes"] for n in res["por_no"]) == 10 and [n["questoes"] for n in res["por_no"]] == [6, 4]
    tentativas = db.query(Tentativa).all()
    assert len(tentativas) == 10 and {t.respondida_em for t in tentativas} == {T0 + timedelta(minutes=40)}
    assert db.query(CartaoRevisao).filter_by(ativo=True).count() == 5  # 4 erros + 1 branco
    estado = simulado.sessao_dict(db, s)
    assert estado["itens"][0]["questao"]["gabarito"] in ("C", "E") and estado["resultado"]["acertos"] == 5
    with pytest.raises(Conflito):
        simulado.salvar_rascunho(db, c["aluno"], s.id, ids[0], resposta="C")

    # recurso após o envio; anulação recalcula o simulado (anulada pontua por padrão)
    errada = next(t for t in tentativas if t.resultado == "erro")
    rec = recursos.abrir(db, c["aluno"], errada.questao_id, "Ambígua", sessao_id=s.id)
    recursos.responder(db, c["professor"], rec.id, "deferido_anulacao", "Procede")
    db.commit()
    db.refresh(s)
    assert (s.resultado["acertos"], s.resultado["erros"], s.resultado["anuladas"]) == (5, 3, 1)
    assert s.resultado["pontos"] == 3.0  # 5 − 3 + 1 (anulada)
    assert db.query(CartaoRevisao).filter_by(ativo=True).count() == 4

    # alteração de gabarito de uma questão certa: vira erro no simulado
    certa = next(t for t in tentativas if t.resultado == "acerto")
    novo = "E" if certa.questao.gabarito == "C" else "C"
    questoes.alterar_gabarito(db, c["professor"], certa.questao_id, novo, "erro material")
    db.commit()
    db.refresh(s)
    assert (s.resultado["acertos"], s.resultado["erros"]) == (4, 4) and s.resultado["pontos"] == 1.0


def test_expiracao_automatica_com_o_que_foi_salvo(db, c, nova_conta):
    _sem_variacao(db, nova_conta)
    _banco(db, c, {"1.1": 10, "2": 10})
    s = simulado.criar(db, c["aluno"], c["edital"].id)
    db.commit()
    q = s.itens[0].questao
    simulado.salvar_rascunho(db, c["aluno"], s.id, q.id, resposta=q.gabarito)
    db.commit()
    tempo.congelar(T0 + timedelta(minutes=61))
    with pytest.raises(Conflito) as e:
        simulado.salvar_rascunho(db, c["aluno"], s.id, s.itens[1].questao_id, resposta="C")
    assert e.value.codigo == "simulado_expirado"
    s = db.get(Sessao, s.id)
    assert s.status == "expirada" and s.encerrada_em == T0 + timedelta(minutes=60)
    assert (s.resultado["acertos"], s.resultado["brancos"]) == (1, 9)
    assert simulado.criar(db, c["aluno"], c["edital"].id).status == "em_andamento"  # liberado para outro


def test_branco_nao_permitido_e_pesos(db, c, nova_conta):
    _sem_variacao(db, nova_conta)
    editais.atualizar(
        db,
        c["aluno"],
        c["edital"].id,
        {"regras_simulado": {"total_questoes": 10, "duracao_min": 60, "permitir_branco": False, "nota_corte": 12, "tipos": ["certo_errado"]}},
    )
    editais.atualizar_no(db, c["aluno"], c["edital"].id, c["nos"]["2"], {"peso_pontuacao": 2})
    banco = _banco(db, c, {"1.1": 10, "2": 10})
    s = simulado.criar(db, c["aluno"], c["edital"].id)
    db.commit()
    ids = [i.questao_id for i in s.itens]
    _responder_tudo(db, c, s, set(ids), branco={ids[0]})
    with pytest.raises(Invalido) as e:
        simulado.enviar(db, c["aluno"], s.id)
    assert e.value.codigo == "branco_nao_permitido"
    _responder_tudo(db, c, s, set(ids))
    simulado.enviar(db, c["aluno"], s.id)
    assert s.resultado["pontos"] == 6 * 1 + 4 * 2 == s.resultado["pontos_max"]  # peso 2 em Administrativo
    assert s.resultado["atingiu_corte"] is True and len(banco["2"]) == 10
    assert [h["id"] for h in simulado.historico(db, c["aluno"].id, c["edital"])] == [s.id]
