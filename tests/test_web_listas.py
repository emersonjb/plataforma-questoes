"""Web das listas de fixação (SPEC §7): criação pelo banco e pelo editor de correção, resolução e tipos de sessão."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from app import tempo
from app.db.models import Ciclo, ListaFixacao, Sessao
from app.services import ciclos, correcao
from tests import fabrica
from tests.test_web_contas import entrar
from tests.test_web_editais import _com_senha, _post, csrf_de

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def _logados(cliente, db, c):
    aluno_web, prof_web = cliente, cliente.__class__(cliente.app)
    entrar(aluno_web, c["aluno"].login, _com_senha(db, c["aluno"]))
    entrar(prof_web, c["professor"].login, _com_senha(db, c["professor"]))
    return aluno_web, prof_web


def _nova_lista(prof_web, eid, ids, **extra):
    dados = {"csrf": csrf_de(prof_web), "acao": "criar", "questoes": [str(i) for i in ids], **extra}
    return prof_web.post(f"/editais/{eid}/listas/nova", data=dados)


def test_lista_livre_pela_web(cliente, db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    eid = c["edital"].id
    qs = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"Assertiva {i}") for i in range(3)])
    aluno_web, prof_web = _logados(cliente, db, c)

    banco = prof_web.get(f"/editais/{eid}/questoes")
    assert 'name="questoes"' in banco.text and "Lista de fixação com as questões marcadas" in banco.text
    assert 'name="questoes"' not in aluno_web.get(f"/editais/{eid}/questoes").text
    r = _nova_lista(prof_web, eid, [q.id for q in qs], titulo="Atos", descricao_md="Para **fixar**")
    assert "Lista criada." in r.text and "<strong>fixar</strong>" in r.text
    lista = db.query(ListaFixacao).one()
    r = _post(prof_web, f"/listas/{lista.id}/questoes", {"acao": "descer", "questao_id": str(qs[0].id)})
    assert r.text.index(f"#{qs[1].id}") < r.text.index(f"#{qs[0].id}")

    # o aluno vê a lista no início, começa, resolve e vê o placar
    assert 'Fazer <span class="grifo">1 lista de fixação</span>' in aluno_web.get("/").text
    assert "Começar" in aluno_web.get("/listas").text
    assert f"#{qs[0].id}" not in aluno_web.get(f"/listas/{lista.id}").text  # o aluno não vê as questões antes
    r = _post(aluno_web, f"/listas/{lista.id}/iniciar", follow_redirects=False)
    sid = int(re.search(r"/sessoes/(\d+)", r.headers["location"]).group(1))
    pagina = aluno_web.get(f"/sessoes/{sid}")
    assert "Lista de fixação: " in pagina.text and "Atos" in pagina.text
    assert 'lista de fixação</span> em andamento' in aluno_web.get("/").text  # rótulo do tipo de sessão no início
    for q in [qs[1], qs[0], qs[2]]:
        _post(aluno_web, f"/sessoes/{sid}/responder", {"questao_id": str(q.id), "resposta": "C"})
    resumo = aluno_web.get(f"/sessoes/{sid}")
    assert "Lista concluída" in resumo.text and "Continuar com mais questões" not in resumo.text
    assert db.get(Sessao, sid).status == "encerrada"
    assert 'Fazer <span class="grifo">' not in aluno_web.get("/").text

    # o professor vê o resultado, não consegue excluir e reabre depois de um tempo
    pagina = prof_web.get(f"/listas/{lista.id}")
    assert "Execução 1" in pagina.text and "Reabrir para o aluno" in pagina.text and "Excluir" not in pagina.text
    tempo.congelar(T0 + timedelta(days=30))
    r = _post(prof_web, f"/listas/{lista.id}/reabrir")
    assert "Lista reaberta para o aluno. A execução anterior foi concluída há 30 dias." in r.text
    r = _post(prof_web, f"/listas/{lista.id}/arquivar", {"arquivada": "1"})
    assert "Lista arquivada." in r.text and "Desarquivar" in r.text

    outro, _ = nova_conta("aluno")
    outro_web = cliente.__class__(cliente.app)
    entrar(outro_web, outro.login, _com_senha(db, outro))
    assert outro_web.get(f"/listas/{lista.id}").status_code == 403


def test_lista_como_tarefa_pelo_editor_de_correcao(cliente, db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    eid = c["edital"].id
    qs = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"Assertiva {i}") for i in range(4)])
    aluno_web, prof_web = _logados(cliente, db, c)
    _post(aluno_web, "/estudar", {"edital_id": str(eid), "quantidade": "1"})
    s = db.query(Sessao).one()
    _post(aluno_web, f"/sessoes/{s.id}/responder", {"questao_id": str(s.itens[0].questao_id), "resposta": "C"})
    tempo.congelar(T0 + timedelta(days=8))
    ciclos.materializar(db, c["edital"])
    ciclo = db.query(Ciclo).filter_by(numero=1).one()
    db.commit()

    assert "Inicie a correção para criar tarefas." in prof_web.get(f"/ciclos/{ciclo.id}/corrigir").text
    _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/iniciar")
    editor = prof_web.get(f"/ciclos/{ciclo.id}/corrigir")
    cor_id = int(re.search(r"/questoes\?correcao_id=(\d+)", editor.text).group(1))
    assert "tarefa da correção em elaboração" in prof_web.get(f"/editais/{eid}/questoes?correcao_id={cor_id}").text
    livres = [q.id for q in qs if q.id != s.itens[0].questao_id][:2]
    r = _nova_lista(prof_web, eid, livres, titulo="Tarefa", correcao_id=str(cor_id))
    assert "aparece para o aluno quando a correção for publicada" in r.text
    assert "Tarefa" in prof_web.get(f"/ciclos/{ciclo.id}/corrigir").text
    assert "Tarefa" not in aluno_web.get("/listas").text  # invisível até a publicação

    _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/publicar", {"mensagem_geral_md": "Bom ciclo."})
    cor = db.get(correcao.Correcao, cor_id)
    assert cor.status == "publicada"
    revisao = aluno_web.get(f"/revisoes/{cor_id}")
    assert "Listas de fixação" in revisao.text and "Tarefa" in revisao.text
    assert "tarefa" in aluno_web.get("/listas").text
