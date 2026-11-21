"""Estatísticas: período personalizado e por ciclo, barra por confiança e matriz ordenável (SPEC §6.11)."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db.models import Ciclo
from app.services import estatisticas, sessoes
from tests import fabrica
from tests.test_web_contas import entrar
from tests.test_web_editais import _com_senha

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)  # 02/03, 09:00 em São Paulo
MEIA_NOITE_SP = timedelta(hours=3)


@pytest.fixture
def c(db, nova_conta):
    """Respostas espalhadas entre dois dias locais e dois ciclos (de 7 dias):

    02/03 09:00  Q0 (tema 2) acerto convicto, Q1 (tema 2) erro convicto
    02/03 23:30  Q4 (tema 1.1) erro duvidoso         ← último instante do dia local 02/03
    03/03 00:30  Q5 (tema 1.2) acerto duvidoso       ← primeiro instante do dia local 03/03
    10/03 09:00  Q2 (tema 2) erro convicto (ciclo 2, em andamento)
    """
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    nos = c["nos"]
    c["qs"] = fabrica.criar_questoes(
        db,
        c["professor"],
        c["edital"],
        [fabrica.ce(nos["2"], f"Q{i}") for i in range(4)] + [fabrica.ce(nos["1.1"], "Q4"), fabrica.ce(nos["1.2"], "Q5")],
    )
    qs = c["qs"]
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    for instante, qid, resposta, duvidosa in [
        (T0, qs[0].id, "C", False),
        (T0, qs[1].id, "E", False),
        (datetime(2026, 3, 3, 2, 30, tzinfo=UTC), qs[4].id, "E", True),
        (datetime(2026, 3, 3, 3, 30, tzinfo=UTC), qs[5].id, "C", True),
        (datetime(2026, 3, 10, 12, 0, tzinfo=UTC), qs[2].id, "E", False),
    ]:
        tempo.congelar(instante)
        sessoes.responder(db, c["aluno"], s.id, qid, resposta, duvidosa=duvidosa)
    tempo.congelar(datetime(2026, 3, 10, 13, 0, tzinfo=UTC))
    db.commit()
    return c


def _respondidas(db, c, periodo="", de="", ate=""):
    f = estatisticas.resolver_periodo(db, c["edital"], periodo, de, ate)
    return estatisticas.do_edital(db, c["aluno"], c["edital"].id, f["inicio"], f["fim"])["desempenho"]["total"]["respondidas"]


def test_periodo_personalizado_no_fuso_com_data_final_incluida(db, c):
    edital = c["edital"]
    f = estatisticas.resolver_periodo(db, edital, "personalizado", "2026-03-02", "2026-03-02")
    assert f["inicio"] == datetime(2026, 3, 2, tzinfo=UTC) + MEIA_NOITE_SP
    assert f["fim"] == datetime(2026, 3, 3, tzinfo=UTC) + MEIA_NOITE_SP
    assert _respondidas(db, c, "personalizado", "2026-03-02", "2026-03-02") == 3  # inclui as 23:30 locais, não as 00:30 do dia 3
    assert _respondidas(db, c, "personalizado", "2026-03-03", "") == 2  # sem limite final
    assert _respondidas(db, c, "personalizado", "", "2026-03-02") == 3  # sem limite inicial
    assert _respondidas(db, c, "personalizado", "", "") == 5

    # datas invertidas são trocadas; data inválida é ignorada
    f = estatisticas.resolver_periodo(db, edital, "personalizado", "2026-03-03", "2026-03-02")
    assert (f["de"].isoformat(), f["ate"].isoformat()) == ("2026-03-02", "2026-03-03")
    assert _respondidas(db, c, "personalizado", "2026-03-03", "2026-03-02") == 4
    f = estatisticas.resolver_periodo(db, edital, "personalizado", "31/02/2026", "2026-03-02")
    assert f["de"] is None and f["inicio"] is None and f["ate"].isoformat() == "2026-03-02"


def test_periodo_por_ciclo_dias_e_valores_desconhecidos(db, c):
    edital = c["edital"]
    ciclo1 = db.query(Ciclo).filter_by(edital_id=edital.id, numero=1).one()
    f = estatisticas.resolver_periodo(db, edital, "ciclo:1")
    assert (f["inicio"], f["fim"], f["ciclo"].id) == (ciclo1.inicio, ciclo1.fim, ciclo1.id)
    assert _respondidas(db, c, "ciclo:1") == 4
    assert _respondidas(db, c, "ciclo:2") == 1  # o ciclo em andamento também pode ser escolhido
    assert db.query(Ciclo).filter_by(edital_id=edital.id, numero=2).one().status == "aberto"
    assert _respondidas(db, c, "7") == 1
    for desconhecido in ("ciclo:9", "ciclo:x", "15", "qualquer"):
        f = estatisticas.resolver_periodo(db, edital, desconhecido)
        assert (f["periodo"], f["inicio"], f["fim"]) == ("", None, None)


def test_ordenacao_da_matriz_por_nivel_com_empates_na_ordem_do_edital(db, c):
    nos = estatisticas.do_edital(db, c["aluno"], c["edital"].id)["desempenho"]["nos"]

    def titulos(arvore):
        return [(n["titulo"], titulos(n["filhos"])) if n["filhos"] else n["titulo"] for n in arvore]

    const = lambda filhos: ("Direito Constitucional", filhos)  # noqa: E731
    assert titulos(nos) == [const(["Direitos fundamentais", "Organização do Estado"]), "Direito Administrativo", "Informática"]
    # Constitucional e Informática empatam com 0 erros convictos: seguem a ordem do edital nos dois sentidos
    assert titulos(estatisticas.ordenar_nos(nos, "erro_convicto", decrescente=True)) == [
        "Direito Administrativo", const(["Direitos fundamentais", "Organização do Estado"]), "Informática"
    ]
    assert titulos(estatisticas.ordenar_nos(nos, "erro_convicto")) == [
        const(["Direitos fundamentais", "Organização do Estado"]), "Informática", "Direito Administrativo"
    ]
    # os filhos são ordenados dentro do seu nível
    assert titulos(estatisticas.ordenar_nos(nos, "acerto_duvidoso", decrescente=True))[0] == const(
        ["Organização do Estado", "Direitos fundamentais"]
    )
    assert titulos(estatisticas.ordenar_nos(nos, "tema", decrescente=True)) == [
        "Informática", "Direito Administrativo", const(["Organização do Estado", "Direitos fundamentais"])
    ]
    assert titulos(estatisticas.ordenar_nos(nos, "inexistente")) == titulos(nos)
    assert titulos(nos)[0] == const(["Direitos fundamentais", "Organização do Estado"])  # a árvore original não muda


def test_ordenacao_por_percentual_usa_o_valor_exato_e_respondidas_em_quantidade():
    def no(titulo, respondidas, erro_convicto):
        return {"titulo": titulo, "respondidas": respondidas, "erro_convicto": erro_convicto, "filhos": []}

    nos = [no("A", 10, 3), no("B", 2, 1), no("C", 4, 2), no("D", 0, 0)]
    ordem = lambda **kw: [n["titulo"] for n in estatisticas.ordenar_nos(nos, **kw)]  # noqa: E731
    assert ordem(coluna="erro_convicto", decrescente=True) == ["A", "C", "B", "D"]
    # B e C empatam em 50%: ordem do edital; A tem 30%; D, sem respostas, conta 0%
    assert ordem(coluna="erro_convicto", decrescente=True, percentuais=True) == ["B", "C", "A", "D"]
    assert ordem(coluna="erro_convicto", percentuais=True) == ["D", "A", "B", "C"]
    assert ordem(coluna="respondidas", decrescente=True, percentuais=True) == ["A", "C", "B", "D"]
    assert estatisticas.percentual(nos[0], "erro_convicto") == 0.3 and estatisticas.percentual(nos[3], "erro_convicto") == 0.0


def _matriz(html: str) -> str:
    return html[html.index('id="matriz"'):html.index("Evolução por ciclo")]


def test_pagina_de_estatisticas(cliente, db, c):
    eid = c["edital"].id
    entrar(cliente, c["aluno"].login, _com_senha(db, c["aluno"]))
    base = f"/editais/{eid}/estatisticas"

    # período: ciclos no seletor, o atual marcado; personalizado com as datas já trocadas e o intervalo efetivo
    r = cliente.get(base)
    assert '<option value="ciclo:1" >Ciclo 1 · 02/03–08/03</option>' in r.text
    assert "Ciclo 2 · 09/03–15/03 (atual)" in r.text
    assert "barra confianca" not in r.text
    r = cliente.get(base, params={"periodo": "personalizado", "de": "2026-03-03", "ate": "2026-03-02"})
    assert 'value="2026-03-02"' in r.text and 'value="2026-03-03"' in r.text
    assert "De 02/03/2026 a 03/03/2026" in r.text and re.search(r"<b>4</b><span>questões respondidas", r.text)
    r = cliente.get(base, params={"periodo": "ciclo:1"})
    assert 'value="ciclo:1" selected' in r.text and "De 02/03/2026 a 08/03/2026" in r.text
    assert 'value="7" selected' in cliente.get(base, params={"dias": "7"}).text  # nome antigo do filtro

    # barra dividida pela confiança: acertos à esquerda, erro convicto na ponta direita
    r = cliente.get(base, params={"confianca": "1"})
    assert "Erro convicto</li>" in r.text and 'name="confianca" value="1" checked' in r.text
    adm = r.text[r.text.index("Direito Administrativo"):]
    assert re.match(
        r'Direito Administrativo</span><span class="barra confianca"[^>]*title="Acerto convicto: 1 \(33%\) · Acerto duvidoso: 0 \(0%\) · Erro duvidoso: 0 \(0%\) · Erro convicto: 2 \(67%\)">'
        r'<span class="acerto-convicto" style="width: 33.33%"></span><span class="erro-convicto" style="width: 66.67%"></span></span>',
        adm,
    )

    # matriz ordenada pelo servidor, com os filtros mantidos nos links do cabeçalho
    r = cliente.get(base, params={"periodo": "ciclo:1", "confianca": "1", "ordem": "erro_convicto"})
    m = _matriz(r.text)
    assert m.index("Direito Administrativo") < m.index("Direito Constitucional")
    assert 'aria-sort="descending"><a href="?periodo=ciclo%3A1&amp;confianca=1&amp;ordem=erro_convicto&amp;sentido=asc#matriz">Erro convicto' in m
    assert '<a href="?periodo=ciclo%3A1&amp;confianca=1#matriz">Tema</a>' in m
    assert 'href="?periodo=ciclo%3A1&amp;confianca=1&amp;ordem=acerto_convicto&amp;sentido=desc#matriz"' in m
    # os outros formulários levam a ordenação adiante
    assert '<input type="hidden" name="ordem" value="erro_convicto"><input type="hidden" name="sentido" value="desc">' in r.text
    m = _matriz(cliente.get(base, params={"ordem": "erro_convicto", "sentido": "asc"}).text)
    assert m.index("Direito Constitucional") < m.index("Direito Administrativo")
    m = _matriz(cliente.get(base).text)
    assert m.index("Direito Constitucional") < m.index("Direito Administrativo") and "aria-sort" not in m
    assert '<a href="?ordem=tema&amp;sentido=desc#matriz">Tema</a>' in m

    # coluna Respondidas, ordenável e sempre em quantidade
    m = _matriz(cliente.get(base, params={"ordem": "respondidas"}).text)
    assert m.index("Direito Administrativo") < m.index("Direito Constitucional")
    assert '<tr><td><strong>Total</strong></td><td class="direita">5</td><td class="direita">2</td><td class="direita">1</td><td class="direita">1</td><td class="direita">1</td></tr>' in m

    # modo percentual: cada categoria sobre as respondidas do tema; o modo segue nos links e formulários
    r = cliente.get(base, params={"mostrar": "percentual", "periodo": "ciclo:1", "ordem": "erro_duvidoso"})
    m = _matriz(r.text)
    assert '<tr><td><strong>Total</strong></td><td class="direita">4</td><td class="direita">25%</td><td class="direita">25%</td><td class="direita">25%</td><td class="direita">25%</td></tr>' in m
    assert re.search(r'Direito Administrativo</td><td class="direita">2</td><td class="direita">50%</td><td class="direita">0%</td><td class="direita">0%</td><td class="direita">50%</td>', m)
    assert m.index("Direito Constitucional") < m.index("Direito Administrativo")  # 50% de erro duvidoso contra 0%
    assert '<a href="?periodo=ciclo%3A1&amp;ordem=erro_duvidoso&amp;sentido=desc#matriz">Quantidade</a>' in m
    assert '<a href="?periodo=ciclo%3A1&amp;mostrar=percentual&amp;ordem=erro_duvidoso&amp;sentido=desc#matriz" aria-current="true">Percentual</a>' in m
    assert 'href="?periodo=ciclo%3A1&amp;mostrar=percentual&amp;ordem=erro_duvidoso&amp;sentido=asc#matriz"' in m
    assert '<input type="hidden" name="mostrar" value="percentual">' in r.text
    m = _matriz(cliente.get(base).text)
    assert '<a href="?#matriz" aria-current="true">Quantidade</a>' in m

    # o professor vinculado vê a mesma página
    prof = cliente.__class__(cliente.app)
    entrar(prof, c["professor"].login, _com_senha(db, c["professor"]))
    assert prof.get(base, params={"periodo": "personalizado", "confianca": "1", "mostrar": "percentual", "ordem": "acerto_duvidoso"}).status_code == 200
