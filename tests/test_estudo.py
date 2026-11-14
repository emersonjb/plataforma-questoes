from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db.models import CartaoRevisao, Tentativa
from app.services import editais, questoes, recursos, revisao, selecao, sessoes
from app.services.erros import Conflito, Invalido, SemPermissao
from tests import fabrica

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    return fabrica.cenario(db, nova_conta)


def _questoes(db, c, n, no="2", tipo=fabrica.ce):
    return fabrica.criar_questoes(db, c["professor"], c["edital"], [tipo(c["nos"][no], f"Q{i}") for i in range(n)])


def _responder(db, c, sessao, questao, certa=True, duvidosa=False):
    resposta = questao.gabarito if certa else ("E" if questao.gabarito == "C" else "C")
    t = sessoes.responder(db, c["aluno"], sessao.id, questao.id, resposta, duvidosa=duvidosa)
    db.commit()
    return t


def _sessao_com(db, c, questao_ids, rng=None):
    """Sessão aberta cobrindo exatamente as questões pedidas (via seleção total do tema)."""
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=200, rng=rng)
    db.commit()
    assert set(questao_ids) <= {i.questao_id for i in s.itens}
    return s


def _cartao(db, c, q):
    return db.query(CartaoRevisao).filter_by(aluno_id=c["aluno"].id, questao_id=q.id).one_or_none()


# --------------------------------------------------------------------------- FSRS


def test_cartao_nasce_no_primeiro_erro_e_acertos_anteriores_sao_ignorados(db, c):
    (q,) = _questoes(db, c, 1)
    s = _sessao_com(db, c, [q.id])
    _responder(db, c, s, q, certa=True, duvidosa=True)
    assert _cartao(db, c, q) is None  # acerto duvidoso não cria cartão

    tempo.congelar(T0 + timedelta(days=1))
    s = _sessao_com(db, c, [q.id])
    _responder(db, c, s, q, certa=False)
    cartao = _cartao(db, c, q)
    assert cartao.ativo and cartao.proxima_em == T0 + timedelta(days=2)  # Again → 1 dia

    # mesmo estado de quem só errou: o acerto anterior não contou
    (q2,) = _questoes(db, c, 1)
    s = _sessao_com(db, c, [q2.id])
    _responder(db, c, s, q2, certa=False)
    assert _cartao(db, c, q2).estado_fsrs["stability"] == cartao.estado_fsrs["stability"]


def test_mapeamento_again_hard_good(db, c):
    qs = _questoes(db, c, 2)
    s = _sessao_com(db, c, [q.id for q in qs])
    for q in qs:
        _responder(db, c, s, q, certa=False)
    tempo.congelar(T0 + timedelta(days=1))
    s = sessoes.criar_erros(db, c["aluno"], c["edital"].id)
    db.commit()
    assert [i.motivo_selecao for i in s.itens] == ["revisao_vencida", "revisao_vencida"]
    _responder(db, c, s, qs[0], certa=True, duvidosa=False)  # Good
    _responder(db, c, s, qs[1], certa=True, duvidosa=True)  # Hard
    bom, dificil = _cartao(db, c, qs[0]), _cartao(db, c, qs[1])
    assert bom.estado_fsrs["difficulty"] < dificil.estado_fsrs["difficulty"]
    assert bom.proxima_em > T0 + timedelta(days=1) and dificil.proxima_em > T0 + timedelta(days=1)
    assert revisao.fila(db, c["aluno"].id, c["edital"])["vencidas"] == 0
    # o cartão nunca sai da fila
    assert revisao.fila(db, c["aluno"].id, c["edital"])["total"] == 2


# --------------------------------------------------------------------------- seleção (§6.3.1)


def test_selecao_ordem_de_preferencia_e_cartoes_nao_vencidos(db, c):
    qs = _questoes(db, c, 8)
    ids = [q.id for q in qs]
    s = _sessao_com(db, c, ids)
    _responder(db, c, s, qs[0], certa=False)  # cartão: vence em 1 dia
    _responder(db, c, s, qs[1], certa=False)
    _responder(db, c, s, qs[2], certa=True)  # respondida, sem cartão (mais antiga)
    tempo.congelar(T0 + timedelta(hours=1))
    s2 = _sessao_com(db, c, ids)
    _responder(db, c, s2, qs[3], certa=True)  # respondida mais recente
    agora = T0 + timedelta(hours=2)

    # antes de vencer: cartões ficam de fora; não respondidas vêm primeiro, depois as mais antigas
    sel = selecao.selecionar(db, c["aluno"].id, ids, 6, momento=agora, rng=random.Random(1))
    assert set(sel.ids[:4]) == {qs[4].id, qs[5].id, qs[6].id, qs[7].id}
    assert sel.ids[4:] == [qs[2].id, qs[3].id]
    assert [m for _, m in sel.itens] == ["nao_respondida"] * 4 + ["mais_antiga"] * 2
    assert sel.de_complemento == 0

    # falta de questões: completa com os cartões não vencidos e avisa
    sel = selecao.selecionar(db, c["aluno"].id, ids, 10, momento=agora, rng=random.Random(1))
    assert sel.obtida == 8 and sel.de_complemento == 2 and sel.ids[6:] == [qs[0].id, qs[1].id]
    assert [m for _, m in sel.itens][6:] == ["complemento", "complemento"]

    # sem repetição dentro da sessão: regra nunca relaxada
    sel = selecao.selecionar(db, c["aluno"].id, ids, 10, ja_na_sessao=set(ids[:7]), momento=agora)
    assert sel.ids == [qs[7].id]


def test_selecao_vencidos_misturados_as_nao_respondidas_e_cota(db, c):
    qs = _questoes(db, c, 30)
    ids = [q.id for q in qs]
    s = _sessao_com(db, c, ids)
    for q in qs[:10]:
        _responder(db, c, s, q, certa=False)
    depois = T0 + timedelta(days=3)

    # sem cota: vencidos e não respondidas formam um único grupo sorteado
    primeiros_vencidos = 0
    for semente in range(40):
        sel = selecao.selecionar(db, c["aluno"].id, ids, 30, momento=depois, rng=random.Random(semente))
        assert sel.obtida == 30 and sel.de_complemento == 0
        primeiros_vencidos += sum(1 for _, m in sel.itens[:10] if m == "revisao_vencida")
    assert 2.0 < primeiros_vencidos / 40 < 4.7  # esperado ≈ 10 × 10/30 = 3,3 (nem tudo antes, nem tudo depois)

    # cota: até N vencidos garantidos na frente, os mais atrasados primeiro
    sel = selecao.selecionar(db, c["aluno"].id, ids, 10, cota_revisao=3, momento=depois, rng=random.Random(7))
    assert [m for _, m in sel.itens[:3]] == ["revisao_vencida"] * 3 and set(sel.ids[:3]) <= set(ids[:10])


def test_sessao_aberta_respeita_teto_de_revisao_e_nos(db, c):
    adm = _questoes(db, c, 20, no="2")
    const = _questoes(db, c, 5, no="1.1")
    excl = _questoes(db, c, 3, no="3")  # tema marcado como excluído
    s = _sessao_com(db, c, [q.id for q in adm])
    assert not {q.id for q in excl} & {i.questao_id for i in s.itens}
    for q in adm[:10]:
        _responder(db, c, s, q, certa=False)
    tempo.congelar(T0 + timedelta(days=5))

    editais.atualizar(db, c["aluno"], c["edital"].id, {"pct_revisao_em_sessao": 0})
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, nos=[c["nos"]["1"]], quantidade=10)
    assert {i.questao_id for i in s.itens} == {q.id for q in const}  # subárvore do nó 1
    assert s.avisos[0]["pedida"] == 10 and s.avisos[0]["obtida"] == 5

    editais.atualizar(db, c["aluno"], c["edital"].id, {"pct_revisao_em_sessao": 30})
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, nos=[c["nos"]["2"]], quantidade=10, rng=random.Random(3))
    motivos = [i.motivo_selecao for i in s.itens]
    assert motivos[:3] == ["revisao_vencida"] * 3 and len(motivos) == 10 and s.avisos == []
    antes = {i.questao_id for i in s.itens}
    r = sessoes.continuar(db, c["aluno"], s.id, rng=random.Random(4))
    depois = [i.questao_id for i in s.itens]
    assert r["acrescentadas"] == 10 and len(set(depois)) == 20 and antes < set(depois)
    r = sessoes.continuar(db, c["aluno"], s.id)
    assert r["acrescentadas"] == 0 and "Não há mais questões" in r["aviso"]["mensagem"]


def test_sessao_de_erros_vencidos_primeiro_e_toda_a_fila(db, c):
    qs = _questoes(db, c, 4)
    s = _sessao_com(db, c, [q.id for q in qs])
    _responder(db, c, s, qs[0], certa=False)
    tempo.congelar(T0 + timedelta(hours=5))
    _responder(db, c, s, qs[1], certa=False)
    with pytest.raises(Conflito) as e:
        sessoes.criar_erros(db, c["aluno"], c["edital"].id)
    assert e.value.codigo == "sem_questoes"
    db.rollback()
    s = sessoes.criar_erros(db, c["aluno"], c["edital"].id, toda_a_fila=True)
    assert [(i.questao_id, i.motivo_selecao) for i in s.itens] == [(qs[0].id, "antecipada"), (qs[1].id, "antecipada")]
    db.commit()
    tempo.congelar(T0 + timedelta(days=1, hours=1))
    s = sessoes.criar_erros(db, c["aluno"], c["edital"].id)
    assert [i.questao_id for i in s.itens] == [qs[0].id]  # só a vencida


# --------------------------------------------------------------------------- fluxo por questão


def test_fluxo_de_resposta_e_validacoes(db, c):
    ce, me, disc = fabrica.criar_questoes(
        db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"]), fabrica.me(c["nos"]["2"]), fabrica.discursiva(c["nos"]["2"])]
    )
    s = _sessao_com(db, c, [ce.id, me.id, disc.id])
    estado = sessoes.sessao_dict(db, s)
    assert all("gabarito" not in i["questao"] for i in estado["itens"])  # gabarito só depois de responder

    with pytest.raises(Invalido):
        sessoes.responder(db, c["aluno"], s.id, me.id, "Z")
    with pytest.raises(Invalido):
        sessoes.responder(db, c["aluno"], s.id, ce.id, "branco")
    with pytest.raises(SemPermissao):
        sessoes.responder(db, c["professor"], s.id, ce.id, "C")
    t = sessoes.responder(db, c["aluno"], s.id, me.id, "a", duvidosa=True, comentario=" chutei ", tempo_gasto_s=42)
    assert (t.resposta, t.resultado, t.duvidosa, t.comentario_aluno, t.tempo_gasto_s) == ("A", "erro", True, "chutei", 42)
    assert t.ciclo_id is not None
    with pytest.raises(Conflito):
        sessoes.responder(db, c["aluno"], s.id, me.id, "B")
    td = sessoes.responder(db, c["aluno"], s.id, disc.id, "Minha resposta")
    assert td.resultado == "pendente" and _cartao(db, c, disc) is None
    estado = sessoes.sessao_dict(db, s)
    respondida = next(i for i in estado["itens"] if i["questao"]["id"] == me.id)
    assert respondida["questao"]["gabarito"] == "B" and respondida["tentativa"]["resultado"] == "erro"
    assert estado["respondidas"] == 2 and estado["erros"] == 1
    assert sessoes.proxima_pendente(s, {me.id, disc.id}).questao_id == ce.id
    sessoes.encerrar(db, c["aluno"], s.id)
    with pytest.raises(Conflito):
        sessoes.responder(db, c["aluno"], s.id, ce.id, "C")
    assert sessoes.obter(db, c["professor"], s.id).id == s.id  # professor vinculado lê


# --------------------------------------------------------------------------- recursos e recálculo


def test_recurso_deferido_altera_gabarito_e_recalcula(db, c):
    q1, q2 = _questoes(db, c, 2)
    s = _sessao_com(db, c, [q1.id, q2.id])
    with pytest.raises(SemPermissao):  # ainda não respondeu
        recursos.abrir(db, c["aluno"], q1.id, "Discordo")
    t1 = _responder(db, c, s, q1, certa=False)
    t2 = _responder(db, c, s, q2, certa=True)
    assert _cartao(db, c, q1).ativo and _cartao(db, c, q2) is None

    r = recursos.abrir(db, c["aluno"], q1.id, "O gabarito está errado: art. 5º")
    assert r.tentativa_id == t1.id and r.sessao_id == s.id
    with pytest.raises(Conflito):
        recursos.abrir(db, c["aluno"], q1.id, "De novo")
    with pytest.raises(Invalido):
        recursos.responder(db, c["professor"], r.id, "deferido_gabarito", "Procede")
    with pytest.raises(Invalido):
        recursos.responder(db, c["professor"], r.id, "indeferido", "  ")
    with pytest.raises(SemPermissao):
        recursos.responder(db, c["aluno"], r.id, "indeferido", "não")
    recursos.responder(db, c["professor"], r.id, "deferido_gabarito", "Procede", novo_gabarito="E")
    db.commit()
    db.expire_all()
    assert r.status == "deferido_gabarito" and db.get(Tentativa, t1.id).resultado == "acerto"
    assert _cartao(db, c, q1).ativo is False  # não restou erro: cartão desativado
    assert questoes.historico(db, c["aluno"], q1.id)[0]["recurso_id"] == r.id
    with pytest.raises(Conflito):
        recursos.responder(db, c["professor"], r.id, "indeferido", "mudei de ideia")

    # o inverso: quem tinha acertado passa a ter erro e ganha cartão datado da resposta
    questoes.alterar_gabarito(db, c["professor"], q2.id, "E", "Erro material")
    db.commit()
    assert db.get(Tentativa, t2.id).resultado == "erro"
    assert _cartao(db, c, q2).proxima_em == T0 + timedelta(days=1)
    assert [x.id for x in recursos.listar(db, c["professor"], status="pendente")] == []
    assert [x.id for x in recursos.listar(db, c["aluno"])] == [r.id]


def test_anulacao_desativa_cartao_e_reativacao_reconstroi(db, c):
    (q,) = _questoes(db, c, 1)
    s = _sessao_com(db, c, [q.id])
    t = _responder(db, c, s, q, certa=False)
    r = recursos.abrir(db, c["aluno"], q.id, "Questão ambígua")
    recursos.responder(db, c["professor"], r.id, "deferido_anulacao", "De fato, anulo.")
    db.commit()
    assert db.get(Tentativa, t.id).resultado == "anulada" and _cartao(db, c, q).ativo is False
    assert selecao.candidatas(db, c["edital"]) == []  # anulada não é mais sorteada
    questoes.reativar(db, c["professor"], q.id, "Engano")
    db.commit()
    assert db.get(Tentativa, t.id).resultado == "erro" and _cartao(db, c, q).ativo is True


def test_recurso_sem_professor_fica_pendente(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    (q,) = _questoes(db, c, 1)
    s = _sessao_com(db, c, [q.id])
    _responder(db, c, s, q, certa=False)
    novo_prof, _ = nova_conta("professor")
    c["edital"].professor_id = None
    db.commit()
    r = recursos.abrir(db, c["aluno"], q.id, "Discordo")
    db.commit()
    assert r.status == "pendente" and recursos.listar(db, c["professor"]) == []
    with pytest.raises(SemPermissao):
        recursos.responder(db, c["professor"], r.id, "indeferido", "não")
    fabrica.vincular(db, c["aluno"], novo_prof, c["edital"])
    assert [x.id for x in recursos.listar(db, novo_prof, status="pendente")] == [r.id]
