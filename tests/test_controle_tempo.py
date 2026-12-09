"""Controle de tempo (SPEC §6.14): alvo, medidas, estatísticas de tempo, simulado, acerto relâmpago,
material do professor, REST, MCP e web."""
from __future__ import annotations

import random
import re
from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db.models import Ciclo, Sessao, Tentativa
from app.services import atividade, ciclos, controle_tempo, correcao, editais, estatisticas, questoes, sessoes, simulado
from app.services.erros import Invalido
from tests import fabrica
from tests.conftest import auth
from tests.test_web_contas import entrar
from tests.test_web_editais import _com_senha, _post

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
T1 = T0 + timedelta(days=2)
REGRAS = {"total_questoes": 10, "duracao_min": 10, "tipos": ["certo_errado", "multipla_escolha"]}  # alvo: 60 s


def _ligar(db, c, ligado=True, alvo=None):
    editais.atualizar(db, c["aluno"], c["edital"].id, {"controle_tempo": ligado, "tempo_alvo_s": alvo})
    db.commit()


@pytest.fixture
def c(db, nova_conta):
    """Primeira sessão (T0), com o alvo de 60 s:

    qa (1.1)        acerto  30 s
    qb (1.1 e 1.2)  erro    90 s   ← conta uma vez só no tema 1
    qc (2)          acerto  60 s   ← exatamente no alvo: rápido
    qe (2)          acerto  1000 s ← descartada (acima de 15 min)
    qf (2)          acerto  sem medida
    qg (2)          discursiva, 300 s (pendente; fora das medidas)
    qh (2)          erro 40 s, depois anulada (fora)

    Revisão (T1): qa acerto 12 s (1/3 de 30 = 10: não é relâmpago); qb acerto 5 s (relâmpago).
    """
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    nos = c["nos"]
    editais.atualizar(db, c["aluno"], c["edital"].id, {"regras_simulado": REGRAS})
    qa, qb, qc, qe, qf, qg, qh = fabrica.criar_questoes(
        db,
        c["professor"],
        c["edital"],
        [
            fabrica.ce(nos["1.1"], "qa"),
            fabrica.ce(nos["1.1"], "qb", nos=[nos["1.1"], nos["1.2"]]),
            fabrica.me(nos["2"], "qc"),
            fabrica.ce(nos["2"], "qe"),
            fabrica.ce(nos["2"], "qf"),
            fabrica.discursiva(nos["2"], "qg"),
            fabrica.ce(nos["2"], "qh"),
        ],
    )
    c.update(qa=qa, qb=qb, qc=qc, qe=qe, qf=qf, qg=qg, qh=qh)
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    for q, resposta, segundos in [
        (qa, "C", 30), (qb, "E", 90), (qc, "B", 60), (qe, "C", 1000), (qf, "C", None), (qg, "Texto", 300), (qh, "E", 40),
    ]:  # fmt: skip
        sessoes.responder(db, c["aluno"], s.id, q.id, resposta, tempo_gasto_s=segundos)
    questoes.anular(db, c["professor"], qh.id, "teste")
    tempo.congelar(T1)
    s2 = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    c["revisao_qa"] = sessoes.responder(db, c["aluno"], s2.id, qa.id, "C", tempo_gasto_s=12)
    c["revisao_qb"] = sessoes.responder(db, c["aluno"], s2.id, qb.id, "C", tempo_gasto_s=5)
    db.commit()
    return c


# --------------------------------------------------------------------------- alvo e medidas


def test_alvo_derivado_explicito_e_validacao(db, c):
    edital = c["edital"]
    assert controle_tempo.alvo_efetivo(edital) == 60  # 10 min ÷ 10 questões
    assert controle_tempo.alvo_derivado({"duracao_min": 195, "total_questoes": 50}) == 234  # 3:54
    assert controle_tempo.alvo_derivado({"duracao_min": 300, "total_questoes": 170}) == 106  # 1:46
    _ligar(db, c, alvo=45)
    assert controle_tempo.alvo_efetivo(edital) == 45 and edital.controle_tempo is True
    d = editais.edital_dict(edital, detalhado=True)
    assert (d["controle_tempo"], d["tempo_alvo_s"], d["tempo_alvo_efetivo_s"]) == (True, 45, 45)
    _ligar(db, c, alvo=None)
    assert controle_tempo.alvo_efetivo(edital) == 60
    for invalido in ({"tempo_alvo_s": 0}, {"tempo_alvo_s": 3601}, {"tempo_alvo_s": 1.5}, {"controle_tempo": "sim"}):
        with pytest.raises(Invalido):
            editais.atualizar(db, c["aluno"], edital.id, invalido)
    db.rollback()
    # a cópia leva o alvo (é da prova), mas não liga o controle de tempo (é escolha do novo dono)
    _ligar(db, c, alvo=50)
    copia = editais.copiar(db, c["aluno"], edital.id)
    assert (copia.tempo_alvo_s, copia.controle_tempo) == (50, False)


def test_medidas_validas_e_mediana():
    assert [controle_tempo.valido(s) for s in (None, 0, 1, 900, 901)] == [False, False, True, True, False]
    assert controle_tempo.mediana([]) is None
    assert controle_tempo.mediana([5, 1, 3]) == 3
    assert controle_tempo.mediana([4, 1, 3, 2]) == 2.5


def test_ritmo_do_simulado():
    assert controle_tempo.ritmo_s(3, 60, 200) == -20
    assert controle_tempo.ritmo_s(3, None, 200) is None
    assert [controle_tempo.texto_ritmo(f) for f in (-20, 60, -60, 61, -179, None)] == [
        "no ritmo", "no ritmo", "no ritmo", "1 min adiantado", "2 min atrasado", "",
    ]  # fmt: skip


# --------------------------------------------------------------------------- estatísticas (§6.14.4)


def test_secao_tempo_so_com_a_opcao_ligada(db, c):
    assert estatisticas.do_edital(db, c["aluno"], c["edital"].id)["tempo"] is None
    assert "tempo_mediano_s" not in estatisticas.do_edital(db, c["aluno"], c["edital"].id)["evolucao_por_ciclo"][0]
    _ligar(db, c)
    e = estatisticas.do_edital(db, c["aluno"], c["edital"].id)
    assert e["tempo"]["alvo_s"] == 60 and e["tempo"]["alvo_derivado"] is True
    assert e["evolucao_por_ciclo"][0]["tempo_mediano_s"] == 30


def test_medianas_quadrantes_e_arvore(db, c):
    t = estatisticas.tempo_do_edital(db, c["aluno"].id, c["edital"])
    total = t["total"]
    # medidas válidas: 30, 90, 60 (primeira sessão) e 12, 5 (revisão)
    assert (total["medidas"], total["descartadas"], total["sem_medida"]) == (5, 1, 1)
    assert (total["mediana_s"], total["mediana_acertos_s"], total["mediana_erros_s"]) == (30, 21, 90)
    assert (total["acima_do_alvo"], total["pct_acima"]) == (1, 0.2)
    assert {q: total[q] for q in estatisticas.QUADRANTES} == {"rapido_certo": 4, "lento_certo": 0, "rapido_errado": 0, "lento_errado": 1}

    por_codigo = {}

    def varrer(nos):
        for n in nos:
            por_codigo[n["codigo"]] = n
            varrer(n["filhos"])

    varrer(t["nos"])
    assert por_codigo["1"]["medidas"] == 4  # qb está em 1.1 e 1.2, mas conta uma vez no tema 1
    assert (por_codigo["1.1"]["medidas"], por_codigo["1.2"]["medidas"]) == (4, 2)
    assert (por_codigo["2"]["medidas"], por_codigo["2"]["rapido_certo"]) == (1, 1)  # 60 s = alvo: rápido
    assert por_codigo["3"]["medidas"] == 0 and por_codigo["3"]["mediana_s"] is None and por_codigo["3"]["pct_acima"] is None


def test_tempo_respeita_filtro_de_tentativas_e_periodo(db, c):
    novas = estatisticas.tempo_do_edital(db, c["aluno"].id, c["edital"], tentativas="novas")["total"]
    revisao = estatisticas.tempo_do_edital(db, c["aluno"].id, c["edital"], tentativas="revisao")["total"]
    assert (novas["medidas"], novas["mediana_s"]) == (3, 60)
    assert (revisao["medidas"], revisao["mediana_s"]) == (2, 8.5)
    so_t1 = estatisticas.tempo_do_edital(db, c["aluno"].id, c["edital"], inicio=T1 - timedelta(hours=1))["total"]
    assert so_t1["medidas"] == 2


def test_ordenacao_das_tabelas_de_tempo_com_vazios_por_ultimo():
    def no(titulo, medidas, mediana, filhos=()):
        return {"titulo": titulo, "medidas": medidas, "mediana_s": mediana, "rapido_certo": medidas, "filhos": list(filhos)}

    nos = [no("A", 2, 40), no("B", 0, None), no("C", 4, 90, [no("C1", 1, 10), no("C2", 3, 95)]), no("D", 1, 40)]
    titulos = lambda ns: [n["titulo"] for n in ns]  # noqa: E731
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "mediana_s", decrescente=True)) == ["C", "A", "D", "B"]
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "mediana_s")) == ["A", "D", "C", "B"]  # empate: ordem do edital
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "mediana_s", True)[0]["filhos"]) == ["C2", "C1"]
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "tema", True)) == ["D", "C", "B", "A"]
    # percentual dos quadrantes: todos 100%, tema sem medidas por último
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "rapido_certo", True, percentuais=True)) == ["A", "C", "D", "B"]
    assert titulos(estatisticas.ordenar_nos_tempo(nos, "coluna_inexistente")) == ["A", "B", "C", "D"]


# --------------------------------------------------------------------------- acerto relâmpago (§6.14.6)


def test_condicoes_do_acerto_relampago():
    r = controle_tempo.eh_relampago
    assert r("acerto", False, "certo_errado", 10, 30)
    assert r("acerto", False, "multipla_escolha", 15, 45)  # no limite dos dois tetos
    assert not r("acerto", False, "certo_errado", 16, 90)  # passou de 15 s
    assert not r("acerto", False, "certo_errado", 11, 30)  # passou de 1/3 da referência
    assert not r("acerto", True, "certo_errado", 5, 30)  # duvidosa
    assert not r("erro", False, "certo_errado", 5, 30)
    assert not r("acerto", False, "discursiva", 5, 30)
    assert not r("acerto", False, "certo_errado", None, 30) and not r("acerto", False, "certo_errado", 0, 30)
    assert not r("acerto", False, "certo_errado", 5, None)


def test_marcas_de_repeticao_e_referencia_pelo_alvo(db, c):
    marcas = controle_tempo.marcas_de_repeticao(db, c["aluno"].id, c["edital"], {c["qa"].id, c["qb"].id, c["qf"].id})
    assert marcas[c["revisao_qb"].id] == {"tentativas_anteriores": 1, "acerto_relampago": True}
    assert marcas[c["revisao_qa"].id] == {"tentativas_anteriores": 1, "acerto_relampago": False}  # 12 s > 30/3
    primeira_qf = db.query(Tentativa).filter_by(questao_id=c["qf"].id).one()
    assert marcas[primeira_qf.id] == {"tentativas_anteriores": 0, "acerto_relampago": False}
    # qf: a primeira não tem medida; a referência é o alvo (60 s → até 15 s)
    tempo.congelar(T1 + timedelta(hours=1))
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    t = sessoes.responder(db, c["aluno"], s.id, c["qf"].id, "C", tempo_gasto_s=14)
    db.commit()
    marcas = controle_tempo.marcas_de_repeticao(db, c["aluno"].id, c["edital"], {c["qf"].id})
    assert marcas[t.id] == {"tentativas_anteriores": 1, "acerto_relampago": True}


def test_pacote_e_atividade_recente(db, c):
    tempo.congelar(T0 + timedelta(days=8))
    ciclos.ciclo_atual(db, c["edital"])
    ciclo1 = db.query(Ciclo).filter_by(edital_id=c["edital"].id, numero=1).one()

    def tentativas_do_pacote(p):
        return {t["tentativa_id"]: t for grupo in p["tentativas"].values() for t in grupo}

    # desligado: repetição e relâmpago sempre, tempo nunca
    p = correcao.pacote(db, c["professor"], ciclo1.id)
    ts = tentativas_do_pacote(p)
    resumida = ts[c["revisao_qb"].id]
    assert resumida["resumida"] is True and resumida["acerto_relampago"] is True and resumida["tentativas_anteriores"] == 1
    assert all("tempo_gasto_s" not in t for t in ts.values()) and p["estatisticas"]["tempo"] is None
    rec = atividade.recente(db, c["professor"], c["edital"].id, questao_id=c["qb"].id)
    assert [(t["tentativas_anteriores"], t["acerto_relampago"]) for t in rec["tentativas"]] == [(1, True), (0, False)]
    assert all("tempo_gasto_s" not in t for t in rec["tentativas"])

    # ligado: o tempo aparece, inclusive nos acertos convictos resumidos
    _ligar(db, c)
    p = correcao.pacote(db, c["professor"], ciclo1.id)
    ts = tentativas_do_pacote(p)
    assert ts[c["revisao_qb"].id]["tempo_gasto_s"] == 5
    completa = next(t for t in ts.values() if t.get("questao", {}).get("id") == c["qb"].id and t["resultado"] == "erro")
    assert (completa["tempo_gasto_s"], completa["tentativas_anteriores"], completa["acerto_relampago"]) == (90, 0, False)
    tempo_pacote = p["estatisticas"]["tempo"]
    assert tempo_pacote["alvo_s"] == 60 and tempo_pacote["total"]["medidas"] == 5
    assert {n["titulo"] for n in tempo_pacote["por_no"]} >= {"Direito Administrativo"} and all(n["medidas"] for n in tempo_pacote["por_no"])
    rec = atividade.recente(db, c["professor"], c["edital"].id, questao_id=c["qb"].id)
    assert [t["tempo_gasto_s"] for t in rec["tentativas"]] == [5, 90]


# --------------------------------------------------------------------------- simulado (§6.14.2)


@pytest.fixture
def cs(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    editais.atualizar(db, c["aluno"], c["edital"].id, {"regras_simulado": {"total_questoes": 2, "duracao_min": 2, "tipos": ["certo_errado"]}})
    fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"S{i}") for i in range(2)])
    c["simulado"] = simulado.criar(db, c["aluno"], c["edital"].id, rng=random.Random(1))
    db.commit()
    return c


def test_tempo_do_simulado_somado_entre_visitas(db, cs):
    s, aluno = cs["simulado"], cs["aluno"]
    q1, q2 = (i.questao_id for i in s.itens)
    simulado.salvar_rascunho(db, aluno, s.id, q1, resposta="C", tempo_s=20)
    assert simulado.somar_tempo(db, aluno, s.id, q1, 15) is True
    for invalido in (0, -3, True, "7", None):  # ignorados
        assert simulado.somar_tempo(db, aluno, s.id, q1, invalido) is False
    assert simulado.somar_tempo(db, aluno, s.id, q2, 9999) is True  # uma visita não passa da duração (120 s)
    assert next(i for i in s.itens if i.questao_id == q2).rascunho_tempo_s == 120
    assert simulado.sessao_dict(db, s)["itens"][0]["rascunho"]["tempo_s"] is not None
    simulado.enviar(db, aluno, s.id, questao_id=q1, tempo_s=5)
    db.commit()
    tentativas = {t.questao_id: t for t in db.query(Tentativa).filter_by(sessao_id=s.id)}
    assert (tentativas[q1].tempo_gasto_s, tentativas[q2].tempo_gasto_s) == (40, 120)
    assert tentativas[q2].resultado == "branco"
    # chegou depois do envio: ignorado em silêncio
    assert simulado.somar_tempo(db, aluno, s.id, q1, 10) is False
    # branco conta como erro nas estatísticas de tempo; 120 s > alvo de 60 s
    t = estatisticas.tempo_do_edital(db, aluno.id, cs["edital"])["total"]
    assert (t["medidas"], t["rapido_certo"], t["lento_errado"]) == (2, 1, 1)


def test_questao_nunca_aberta_fica_sem_medida(db, cs):
    s, aluno = cs["simulado"], cs["aluno"]
    simulado.enviar(db, aluno, s.id)
    db.commit()
    assert [t.tempo_gasto_s for t in db.query(Tentativa).filter_by(sessao_id=s.id)] == [None, None]


# --------------------------------------------------------------------------- REST e MCP


def test_api_configuracao_e_estatisticas(cliente, db, c):
    h = auth(c["token_aluno"])
    base = f"/api/v1/editais/{c['edital'].id}"
    assert cliente.get(f"{base}/estatisticas", headers=h).json()["tempo"] is None
    r = cliente.patch(base, json={"controle_tempo": True, "tempo_alvo_s": 90}, headers=h).json()
    assert (r["controle_tempo"], r["tempo_alvo_s"], r["tempo_alvo_efetivo_s"]) == (True, 90, 90)
    r = cliente.patch(base, json={"tempo_alvo_s": None}, headers=h).json()
    assert (r["tempo_alvo_s"], r["tempo_alvo_efetivo_s"]) == (None, 60)
    est = cliente.get(f"{base}/estatisticas", params={"tentativas": "revisao"}, headers=h).json()
    assert est["tempo"]["total"]["medidas"] == 2 and est["tempo"]["alvo_s"] == 60
    r = cliente.patch(base, json={"tempo_alvo_s": 0}, headers=h)
    assert r.status_code == 422 and r.json()["erro"] == "invalido"


def test_mcp_configurar_estatisticas_e_atividade(db, c, mcp_cliente):
    from tests.test_mcp import Mcp

    aluno, prof = Mcp(mcp_cliente, c["token_aluno"]), Mcp(mcp_cliente, c["token_prof"])
    r = aluno.chamar("configurar_edital", edital_id=c["edital"].id, controle_tempo=True, tempo_alvo_s=75)
    assert (r["controle_tempo"], r["tempo_alvo_efetivo_s"]) == (True, 75)
    est = prof.chamar("estatisticas_aluno", edital_id=c["edital"].id)
    assert est["tempo"]["alvo_s"] == 75 and est["tempo"]["total"]["medidas"] == 5
    rec = prof.chamar("atividade_recente", edital_id=c["edital"].id, questao_id=c["qb"].id)
    assert [(t["acerto_relampago"], t["tempo_gasto_s"]) for t in rec["tentativas"]] == [(True, 5), (False, 90)]


@pytest.fixture
def mcp_cliente():
    from fastapi.testclient import TestClient

    from app.main import criar_app

    with TestClient(criar_app(inicializar=False)) as cliente:
        yield cliente


# --------------------------------------------------------------------------- web


def test_web_configuracao_do_edital(cliente, db, c):
    entrar(cliente, c["aluno"].login, _com_senha(db, c["aluno"]))
    url = f"/editais/{c['edital'].id}/config"
    r = cliente.get(url)
    assert 'name="controle_tempo"' in r.text and 'placeholder="1:00"' in r.text and "10 min ÷ 10 = 1:00" in r.text
    form = {
        "titulo": "Analista", "ciclo_intervalo_dias": "7", "pct_revisao_em_sessao": "30", "limiar_acerto_discursiva": "60",
        "duracao_min": "10", "total_questoes": "10", "pont_acerto": "1", "pont_erro": "0", "pont_branco": "0",
        "tipos": "certo_errado", "controle_tempo": "on", "tempo_alvo": "1:45",
    }  # fmt: skip
    _post(cliente, url, form)
    db.refresh(c["edital"])
    assert (c["edital"].controle_tempo, c["edital"].tempo_alvo_s) == (True, 105)
    assert 'value="1:45"' in cliente.get(url).text
    r = _post(cliente, url, {**form, "tempo_alvo": "1:75"})
    assert r.status_code == 400 and "Tempo-alvo" in r.text
    _post(cliente, url, {**form, "tempo_alvo": "", "controle_tempo": ""})
    db.refresh(c["edital"])
    assert (c["edital"].controle_tempo, c["edital"].tempo_alvo_s) == (False, None)


def test_web_sessao_cronometro_e_tempo_no_gabarito(cliente, db, c):
    entrar(cliente, c["aluno"].login, _com_senha(db, c["aluno"]))
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    db.commit()
    r = cliente.get(f"/sessoes/{s.id}")
    assert "data-cronometrar" in r.text and "data-relogio-questao" not in r.text  # mede sempre, mostra só ligado
    qid = str(c["qa"].id)  # certo/errado: tem alvo
    r = _post(cliente, f"/sessoes/{s.id}/responder", {"questao_id": qid, "resposta": "C", "tempo_gasto_s": "70"})
    assert "tempo-gasto" not in r.text

    _ligar(db, c)
    r = cliente.get(f"/sessoes/{s.id}")
    assert "data-relogio-questao" in r.text
    r = cliente.get(f"/sessoes/{s.id}?q={qid}")
    assert 'class="tempo-gasto"' in r.text and '<span class="grifo liso">1:10</span>' in r.text and "alvo 1:00" in r.text


def test_web_simulado_ritmo_tempo_e_envio(cliente, db, cs):
    entrar(cliente, cs["aluno"].login, _com_senha(db, cs["aluno"]))
    s = cs["simulado"]
    q1, q2 = (i.questao_id for i in s.itens)
    r = cliente.get(f"/simulados/{s.id}")
    assert 'data-cronometrar="simulado"' in r.text and "data-ritmo" not in r.text
    editais.atualizar(db, cs["aluno"], cs["edital"].id, {"controle_tempo": True})
    db.commit()
    tempo.congelar(T0 + timedelta(seconds=90))
    r = cliente.get(f"/simulados/{s.id}")
    assert "data-relogio-questao" in r.text and "Nesta:" in r.text
    assert re.search(r"data-ritmo[^>]*>1 min atrasado<", r.text)  # 0 respondidas × 60 s − 90 s

    r = _post(cliente, f"/simulados/{s.id}/tempo", {"questao_id": str(q1), "tempo_s": "12"})
    assert r.status_code == 204
    r = cliente.post(
        f"/simulados/{s.id}/rascunho",
        data={"questao_id": str(q1), "resposta": "C", "tempo_s": "8", "csrf": cliente.cookies["csrf"]},
        headers={"HX-Request": "true"},
    )
    assert 'data-respondidas="1"' in r.text
    _post(cliente, f"/simulados/{s.id}/enviar", {"questao_id": str(q2), "tempo_s": "30"})
    db.expire_all()
    tentativas = {t.questao_id: t.tempo_gasto_s for t in db.query(Tentativa).filter_by(sessao_id=s.id)}
    assert tentativas == {q1: 20, q2: 30}
    assert db.get(Sessao, s.id).status == "encerrada"
    r = cliente.get(f"/simulados/{s.id}")
    assert "mediana por questão: 0:25" in r.text and "0 questões passaram do alvo" in r.text and 'class="tempo-gasto"' in r.text
    # depois do envio, o tempo que chega é ignorado sem erro
    assert _post(cliente, f"/simulados/{s.id}/tempo", {"questao_id": str(q1), "tempo_s": "5"}).status_code == 204


def test_web_estatisticas_secao_tempo(cliente, db, c):
    entrar(cliente, c["aluno"].login, _com_senha(db, c["aluno"]))
    base = f"/editais/{c['edital'].id}/estatisticas"
    assert 'id="tempo"' not in cliente.get(base).text
    _ligar(db, c)
    r = cliente.get(base)
    assert 'id="tempo"' in r.text and "Tempo por tema" in r.text and "Tempo × acerto por tema" in r.text
    assert "Tempo mediano" in r.text and "1 medida acima de 15 minutos ficou de fora" in r.text
    r = cliente.get(base, params={"ordem_tempo": "mediana_s", "tentativas": "novas", "mostrar": "percentual"})
    assert 'aria-sort="descending"' in r.text
    # a ordenação da tabela de tempo fica nos links das outras tabelas e no seletor de modo
    assert re.search(r'href="\?[^"]*ordem_tempo=mediana_s[^"]*#matriz"', r.text)
    assert re.search(r'href="\?[^"]*ordem_tempo=mediana_s[^"]*#tempo-acerto"', r.text)
    assert 'name="ordem_tempo" value="mediana_s"' in r.text
    # o professor vinculado vê a mesma seção
    prof = cliente.__class__(cliente.app)
    entrar(prof, c["professor"].login, _com_senha(db, c["professor"]))
    assert "Tempo por tema" in prof.get(base).text
