from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.db import sessao as db_sessao
from app.db.models import CartaoRevisao, Ciclo, Edital, Tentativa
from app.services import ciclos, correcao, editais, fichas, recursos, resumos, sessoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from tests import fabrica

# 02/03/2026 12:00 UTC = 09:00 em São Paulo
T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
MEIA_NOITE_SP = timedelta(hours=3)  # meia-noite local em UTC


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)  # ciclo de 7 dias
    c["qs"] = fabrica.criar_questoes(
        db,
        c["professor"],
        c["edital"],
        [fabrica.ce(c["nos"]["2"], f"Q{i}") for i in range(4)] + [fabrica.discursiva(c["nos"]["1.1"])],
    )
    return c


def _estudar(db, c, respostas: dict[int, tuple[str, bool]]):
    """respostas: questao_id -> (resposta, duvidosa)."""
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    ts = {}
    for qid, (resp, duv) in respostas.items():
        ts[qid] = sessoes.responder(db, c["aluno"], s.id, qid, resp, duvidosa=duv, comentario="achei difícil" if duv else None)
    db.commit()
    return ts


def test_materializacao_de_ciclos_e_mudanca_de_intervalo(db, c):
    edital = c["edital"]
    c1 = ciclos.ciclo_atual(db, edital)
    assert (c1.numero, c1.status, c1.inicio) == (1, "aberto", edital.criado_em)
    assert c1.fim == datetime(2026, 3, 9, tzinfo=UTC) + MEIA_NOITE_SP  # meia-noite local, 7 dias depois
    _estudar(db, c, {c["qs"][0].id: ("C", False)})

    # mudar o intervalo não mexe no ciclo aberto
    editais.atualizar(db, c["aluno"], edital.id, {"ciclo_intervalo_dias": 3})
    db.commit()
    assert ciclos.ciclo_atual(db, edital).fim == c1.fim

    tempo.congelar(datetime(2026, 3, 16, 12, tzinfo=UTC))  # 14 dias depois
    atual = ciclos.ciclo_atual(db, edital)
    db.commit()
    todos = db.query(Ciclo).order_by(Ciclo.numero).all()
    assert [(x.numero, x.status) for x in todos] == [
        (1, "aguardando_correcao"),
        (2, "sem_atividade"),
        (3, "sem_atividade"),
        (4, "aberto"),
    ]
    assert todos[1].inicio == c1.fim and todos[1].fim - todos[1].inicio == timedelta(days=3)  # novo intervalo
    assert atual.id == todos[3].id and atual.inicio <= tempo.agora() < atual.fim


def test_materializacao_simultanea_nao_quebra(db, c, monkeypatch):
    """Duas requisições materializando o mesmo ciclo ao mesmo tempo (ex.: `status` do aluno e `pendencias`
    do professor logo após a virada): a que chega depois reaproveita o ciclo criado pela primeira."""
    edital_id = c["edital"].id
    ciclos.ciclo_atual(db, c["edital"])
    db.commit()
    tempo.congelar(datetime(2026, 3, 10, 12, tzinfo=UTC))  # o ciclo 1 terminou

    original = ciclos._teve_atividade
    disparou = []

    def outra_requisicao_no_meio(sessao, ciclo):
        # Esta requisição já leu o ciclo 1 como o último; outra cria o ciclo 2 e grava antes dela.
        if not disparou:
            disparou.append(True)
            with db_sessao.transacao() as outra:
                assert ciclos.ciclo_atual(outra, outra.get(Edital, edital_id)).numero == 2
        return original(sessao, ciclo)

    monkeypatch.setattr(ciclos, "_teve_atividade", outra_requisicao_no_meio)
    with db_sessao.transacao() as esta:
        atual = ciclos.ciclo_atual(esta, esta.get(Edital, edital_id))
        assert atual.numero == 2
    assert disparou
    assert [(x.numero, x.status) for x in db.query(Ciclo).order_by(Ciclo.numero)] == [(1, "sem_atividade"), (2, "aberto")]


def test_fluxo_completo_de_correcao(db, c):
    q1, q2, q3, q4, disc = c["qs"]
    ts = _estudar(db, c, {q1.id: ("E", False), q2.id: ("E", True), q3.id: ("C", True), q4.id: ("C", False), disc.id: ("Minha redação", False)})
    r_aluno = resumos.enviar(db, c["aluno"], c["edital"].id, c["nos"]["2"], "Atos administrativos", "Resumo sobre atos")
    rec = recursos.abrir(db, c["aluno"], q1.id, "Discordo do gabarito")
    db.commit()
    ciclo1 = ciclos.ciclo_atual(db, c["edital"])
    with pytest.raises(Conflito) as e:
        correcao.iniciar(db, c["professor"], ciclo1.id)
    assert e.value.codigo == "ciclo_aberto"

    tempo.congelar(T0 + timedelta(days=8))
    pend = correcao.pendencias(db, c["professor"])
    assert [x["numero"] for x in pend["editais"][0]["ciclos_aguardando_correcao"]] == [1]
    assert len(pend["editais"][0]["recursos_pendentes"]) == 1

    p = correcao.pacote(db, c["professor"], ciclo1.id)
    assert p["contagem"] == {"erro_convicto": 1, "erro_duvidoso": 1, "acerto_duvidoso": 1, "acerto_convicto": 1, "anuladas": 0, "discursivas": 1}
    erro = p["tentativas"]["erro_convicto"][0]
    assert erro["questao"]["gabarito"] == "C" and erro["comentarios_anteriores"] == []
    assert erro["taxa_acerto_nos_temas"][0]["taxa_acerto"] == 0.5
    assert p["tentativas"]["erro_duvidoso"][0]["conteudo_do_aluno"]["comentario"] == "achei difícil"
    assert p["resumos_do_aluno"][0]["conteudo_do_aluno"]["conteudo_md"] == "Resumo sobre atos"
    assert p["recursos_pendentes"][0]["conteudo_do_aluno"]["texto_md"] == "Discordo do gabarito"
    assert p["ficha_geral"]["versao"] == 0 and p["ficha_edital"]["versao"] == 0 and p["correcao"] is None

    cor = correcao.iniciar(db, c["professor"], ciclo1.id)
    assert correcao.iniciar(db, c["professor"], ciclo1.id).id == cor.id  # retoma
    correcao.adicionar_comentarios(
        db, c["professor"], cor.id, [{"tentativa_id": ts[q1.id].id, "texto_md": "Veja o art. 37."}, {"tentativa_id": ts[q2.id].id, "texto_md": "Quase."}]
    )
    correcao.adicionar_comentarios(db, c["professor"], cor.id, [{"tentativa_id": ts[q1.id].id, "texto_md": "Veja o art. 37, caput."}])
    assert [k.texto_md for k in cor.comentarios] == ["Veja o art. 37, caput.", "Quase."]  # reenviar substitui
    with pytest.raises(Invalido):
        correcao.adicionar_comentarios(db, c["professor"], cor.id, [{"tentativa_id": 99999, "texto_md": "x"}])
    correcao.adicionar_resumo_professor(
        db, c["professor"], cor.id, titulo="Princípios", conteudo_md="LIMPE: \\(L+I+M+P+E\\)", perguntas=["O que é impessoalidade?", "Cite um exemplo."], no_id=c["nos"]["2"]
    )
    recursos.responder(db, c["professor"], rec.id, "indeferido", "O gabarito está correto.")
    fichas.escrever_geral(db, c["professor"], c["aluno"].id, "Aluno dedicado.", 0)
    fichas.escrever_edital(db, c["professor"], c["edital"].id, "Fraco em atos.", 0)
    db.commit()

    # em elaboração: invisível ao aluno, e a nota da discursiva ainda não vale
    correcao.avaliar(db, c["professor"], cor.id, [{"tipo": "discursiva", "id": ts[disc.id].id, "nota": 40, "feedback_md": "Faltou fundamentar."}])
    db.commit()
    assert correcao.listar(db, c["aluno"]) == []
    with pytest.raises(NaoEncontrado):
        correcao.obter(db, c["aluno"], cor.id)
    assert db.get(Tentativa, ts[disc.id].id).resultado == "pendente"
    assert resumos.resumo_dict(db, c["aluno"], r_aluno)["nota"] is None
    assert resumos.resumos_do_professor(db, c["aluno"]) == []

    with pytest.raises(Invalido) as e:  # falta avaliar o resumo
        correcao.publicar(db, c["professor"], cor.id)
    assert e.value.codigo == "avaliacoes_pendentes" and "resumos" in e.value.mensagem
    with pytest.raises(Invalido):
        correcao.avaliar(db, c["professor"], cor.id, [{"tipo": "resumo", "id": r_aluno.id, "nota": 101}])
    correcao.avaliar(db, c["professor"], cor.id, [{"tipo": "resumo", "id": r_aluno.id, "nota": 85, "feedback_md": "Bom."}])
    with pytest.raises(Conflito):
        resumos.editar(db, c["aluno"], r_aluno.id, conteudo_md="mudei")
    correcao.publicar(db, c["professor"], cor.id, "Bom ciclo!")
    db.commit()

    assert ciclo1.status == "corrigido" and cor.status == "publicada"
    t_disc = db.get(Tentativa, ts[disc.id].id)
    assert t_disc.resultado == "erro"  # 40 < limiar 60
    cartao = db.query(CartaoRevisao).filter_by(questao_id=disc.id).one()
    assert cartao.ativo and cartao.proxima_em == T0 + timedelta(days=1)  # datado de quando o aluno respondeu
    with pytest.raises(Conflito):
        correcao.adicionar_comentarios(db, c["professor"], cor.id, [{"tentativa_id": ts[q3.id].id, "texto_md": "tarde"}])

    # aluno lê
    assert [x.id for x in correcao.listar(db, c["aluno"])] == [cor.id]
    pend_aluno = correcao.pendencias_do_aluno(db, c["aluno"])["editais"][0]
    assert len(pend_aluno["correcoes_nao_lidas"]) == 1 and pend_aluno["perguntas_a_responder"] == 2
    d = correcao.correcao_dict(db, c["aluno"], correcao.obter(db, c["aluno"], cor.id, marcar_lida=True))
    assert d["mensagem_geral_md"] == "Bom ciclo!" and len(d["comentarios"]) == 2 and d["lida_em"] is not None
    assert resumos.resumo_dict(db, c["aluno"], r_aluno)["nota"] == 85
    assert fichas.ler_edital(db, c["aluno"], c["edital"].id)["conteudo_md"] == "Fraco em atos."

    # perguntas abertas: uma resposta por pergunta, editável até o fim do ciclo
    pergunta = d["resumos_professor"][0]["perguntas"][0]
    resp = resumos.responder_pergunta(db, c["aluno"], pergunta["id"], "É tratar todos igualmente.")
    assert resumos.responder_pergunta(db, c["aluno"], pergunta["id"], "Versão 2").id == resp.id
    db.commit()
    ciclo2 = ciclos.ciclo_atual(db, c["edital"])
    assert resp.ciclo_id == ciclo2.id
    tempo.congelar(T0 + timedelta(days=15))
    with pytest.raises(Conflito) as e:
        resumos.responder_pergunta(db, c["aluno"], pergunta["id"], "Versão 3")
    assert e.value.codigo == "resposta_fechada"

    # correção seguinte: resposta aberta a avaliar e comentários anteriores no pacote
    p2 = correcao.pacote(db, c["professor"], ciclo2.id)
    assert p2["respostas_abertas"][0]["conteudo_do_aluno"]["conteudo_md"] == "Versão 2"
    assert p2["respostas_abertas"][0]["resumo_de_origem"]["titulo"] == "Princípios"
    assert p2["notas_anteriores"]["resumos"][0]["nota"] == 85 and p2["notas_anteriores"]["discursivas"][0]["nota"] == 40
    assert p2["ficha_geral"]["versao"] == 1


def test_pacote_resume_acertos_convictos(db, c):
    q1, q2, q3, _, _ = c["qs"]
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id, quantidade=50)
    sessoes.responder(db, c["aluno"], s.id, q1.id, "C")  # acerto convicto sem comentário
    sessoes.responder(db, c["aluno"], s.id, q2.id, "C", comentario="pela regra do art. 37")  # com comentário
    sessoes.responder(db, c["aluno"], s.id, q3.id, "E")  # erro convicto
    db.commit()
    tempo.congelar(T0 + timedelta(days=8))
    ciclos.ciclo_atual(db, c["edital"])
    ciclo1 = db.query(Ciclo).filter_by(edital_id=c["edital"].id, numero=1).one()

    p = correcao.pacote(db, c["professor"], ciclo1.id)
    assert p["acertos_convictos_completos"] is False and p["contagem"]["acerto_convicto"] == 2
    resumida, completa = sorted(p["tentativas"]["acerto_convicto"], key=lambda t: "resumida" not in t)
    assert resumida["resumida"] is True and resumida["questao"]["id"] == q1.id and resumida["resposta"] == "C"
    assert resumida["questao"]["nos"] == [{"id": n.id, "codigo": n.codigo} for n in q1.nos]
    assert "enunciado_md" not in resumida["questao"] and resumida["comentarios_anteriores"] == 0
    assert "resumida" not in completa and completa["questao"]["enunciado_md"] == q2.enunciado_md  # o aluno comentou
    assert completa["conteudo_do_aluno"]["comentario"] == "pela regra do art. 37"

    erro = p["tentativas"]["erro_convicto"][0]["questao"]
    assert erro["gabarito"] == q3.gabarito and erro["nos"] and erro["origem"]
    assert not {"criado_em", "atualizado_em", "edital_id", "autor_professor_id", "copiada_de_questao_id"} & erro.keys()
    assert all(erro[k] is not None for k in erro if k.startswith("origem_"))

    tudo = correcao.pacote(db, c["professor"], ciclo1.id, acertos_convictos_completos=True)
    assert tudo["acertos_convictos_completos"] is True
    assert all("resumida" not in t and t["questao"]["enunciado_md"] for t in tudo["tentativas"]["acerto_convicto"])


def test_ordem_de_publicacao_e_heranca_na_troca_de_professor(db, c, nova_conta):
    q1, q2 = c["qs"][0], c["qs"][1]
    _estudar(db, c, {q1.id: ("E", False)})
    tempo.congelar(T0 + timedelta(days=8))
    _estudar(db, c, {q2.id: ("E", False)})
    tempo.congelar(T0 + timedelta(days=15))
    pend = correcao.pendencias(db, c["professor"])["editais"][0]["ciclos_aguardando_correcao"]
    ciclo1, ciclo2 = (db.get(Ciclo, x["id"]) for x in pend)
    cor2 = correcao.iniciar(db, c["professor"], ciclo2.id)
    with pytest.raises(Conflito) as e:
        correcao.publicar(db, c["professor"], cor2.id)
    assert e.value.codigo == "ciclos_anteriores_pendentes"
    cor1 = correcao.iniciar(db, c["professor"], ciclo1.id, "rascunho do primeiro professor")
    db.commit()

    # troca de professor: o novo herda a correção em elaboração e os ciclos pendentes
    novo, _ = nova_conta("professor")
    fabrica.vincular(db, c["aluno"], novo, c["edital"])
    db.refresh(cor1)
    assert cor1.professor_id == novo.id and cor1.mensagem_geral_md == "rascunho do primeiro professor"
    with pytest.raises(SemPermissao):
        correcao.publicar(db, c["professor"], cor1.id)
    with pytest.raises(SemPermissao):
        correcao.pacote(db, c["professor"], ciclo1.id)
    assert len(correcao.pendencias(db, novo)["editais"][0]["ciclos_aguardando_correcao"]) == 2
    correcao.publicar(db, novo, cor1.id)
    correcao.publicar(db, novo, cor2.id)
    assert correcao.pendencias(db, novo)["editais"][0]["ciclos_aguardando_correcao"] == []


def test_fichas_permissoes_e_conflito_de_versao(db, c, nova_conta):
    aluno, prof, eid = c["aluno"], c["professor"], c["edital"].id
    estranho_prof, _ = nova_conta("professor")
    outro_aluno, _ = nova_conta("aluno")
    f = fichas.escrever_geral(db, aluno, aluno.id, "Tenho pouco tempo.", 0)
    assert f["versao"] == 1
    f = fichas.escrever_geral(db, prof, aluno.id, "Tem pouco tempo; prefere exemplos.", 1)
    with pytest.raises(Conflito) as e:
        fichas.escrever_geral(db, aluno, aluno.id, "sobrescrevendo", 1)
    assert e.value.codigo == "conflito_de_versao" and e.value.status == 409
    for intruso in (estranho_prof, outro_aluno):
        with pytest.raises(SemPermissao):
            fichas.ler_geral(db, intruso, aluno.id)
        with pytest.raises(SemPermissao):
            fichas.ler_edital(db, intruso, eid)
    with pytest.raises(SemPermissao):  # o aluno só lê a ficha do edital
        fichas.escrever_edital(db, aluno, eid, "x", 0)
    fichas.escrever_edital(db, prof, eid, "Percepções", 0)
    with pytest.raises(Conflito):
        fichas.escrever_edital(db, prof, eid, "de novo", 0)
    assert fichas.ler_edital(db, aluno, eid)["conteudo_md"] == "Percepções"


def test_matriz_de_permissoes_sobre_dados_do_aluno(db, c, nova_conta):
    from app.services import estatisticas

    estranho_prof, _ = nova_conta("professor")
    outro_aluno, _ = nova_conta("aluno")
    admin, _ = nova_conta("admin")
    _estudar(db, c, {c["qs"][0].id: ("C", False)})
    eid = c["edital"].id
    assert estatisticas.do_edital(db, c["aluno"], eid)["desempenho"]["total"]["respondidas"] == 1
    assert estatisticas.do_edital(db, c["professor"], eid)["desempenho"]["total"]["taxa_acerto"] == 1.0
    for intruso in (estranho_prof, outro_aluno, admin):
        with pytest.raises(SemPermissao):
            estatisticas.do_edital(db, intruso, eid)
    with pytest.raises(SemPermissao):
        resumos.listar(db, estranho_prof, eid)
    with pytest.raises(SemPermissao):
        resumos.enviar(db, outro_aluno, eid, c["nos"]["2"], "t", "c")
    with pytest.raises(SemPermissao):
        correcao.pendencias(db, c["aluno"])
    assert recursos.listar(db, estranho_prof) == []
