from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from app import tempo
from app.db.models import Ciclo, Correcao, PerguntaAberta, RespostaAberta, ResumoAluno, Sessao, Tentativa
from tests import fabrica
from tests.conftest import auth
from tests.test_web_contas import entrar
from tests.test_web_editais import _com_senha, _post

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def _cenario(db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    c["qs"] = fabrica.criar_questoes(
        db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"Assertiva {i}") for i in range(3)] + [fabrica.discursiva(c["nos"]["2"])]
    )
    return c


def test_fluxo_web_completo_de_ciclo_e_correcao(cliente, db, nova_conta):
    c = _cenario(db, nova_conta)
    eid = c["edital"].id
    aluno_web, prof_web = cliente, cliente.__class__(cliente.app)
    entrar(aluno_web, c["aluno"].login, _com_senha(db, c["aluno"]))
    entrar(prof_web, c["professor"].login, _com_senha(db, c["professor"]))

    # aluno estuda, envia resumo e edita a ficha geral
    _post(aluno_web, "/estudar", {"edital_id": str(eid), "quantidade": "10"})
    sessao = db.query(Sessao).one()
    for item in sessao.itens:
        q = item.questao
        resposta = "Texto da discursiva" if q.tipo == "discursiva" else ("E" if q.gabarito == "C" else "C")
        _post(aluno_web, f"/sessoes/{sessao.id}/responder", {"questao_id": str(q.id), "resposta": resposta, "comentario": "não sei"})
    r = _post(aluno_web, "/resumos", {"edital_id": str(eid), "no_id": str(c["nos"]["2"]), "titulo": "Atos", "conteudo_md": "Meu resumo com \\(x\\)"})
    assert "Resumo enviado" in r.text and "aguardando correção" in r.text
    resumo = db.query(ResumoAluno).one()
    r = _post(aluno_web, "/resumos", {"edital_id": str(eid), "no_id": "", "titulo": "Sem tema", "conteudo_md": "x"})
    assert r.status_code == 400 and "Escolha um tema" in r.text
    r = _post(aluno_web, f"/resumos/{resumo.id}", {"titulo": "Atos administrativos", "conteudo_md": "Versão 2"})
    assert "Resumo atualizado." in r.text and "Versão 2" in r.text
    r = _post(aluno_web, f"/alunos/{c['aluno'].id}/ficha", {"conteudo_md": "Estudo à noite.", "versao": "0"})
    assert "Ficha geral salva." in r.text and "Estudo à noite." in r.text
    r = _post(aluno_web, f"/alunos/{c['aluno'].id}/ficha", {"conteudo_md": "conflito", "versao": "0"})
    assert "alterada por outra pessoa" in r.text

    # o ciclo termina; o professor vê a pendência e corrige pelo editor web
    tempo.congelar(T0 + timedelta(days=8))
    r = prof_web.get("/")
    assert "1 ciclo(s) a corrigir" in r.text
    ciclo = db.query(Ciclo).filter_by(numero=1).one()
    r = prof_web.get(f"/ciclos/{ciclo.id}/corrigir")
    assert "Erros convictos (3)" in r.text and "Iniciar correção" in r.text and "não sei" in r.text
    assert aluno_web.get(f"/ciclos/{ciclo.id}/corrigir").status_code == 403
    _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/iniciar")
    tentativas = db.query(Tentativa).order_by(Tentativa.id).all()
    objetiva = next(t for t in tentativas if t.questao.tipo != "discursiva")
    disc = next(t for t in tentativas if t.questao.tipo == "discursiva")
    r = _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/comentario", {"tentativa_id": str(objetiva.id), "texto_md": "Reveja o **art. 37**."})
    assert "Comentário salvo." in r.text and "comentada" in r.text
    r = _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/publicar", {"mensagem_geral_md": "Vamos lá"})
    assert "Ainda falta avaliar" in r.text
    _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/avaliacao", {"tipo": "resumo", "id": str(resumo.id), "nota": "80", "feedback_md": "Bom resumo."})
    r = _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/avaliacao", {"tipo": "discursiva", "id": str(disc.id), "nota": "abc"})
    assert "Informe uma nota de 0 a 100" in r.text
    _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/avaliacao", {"tipo": "discursiva", "id": str(disc.id), "nota": "70", "feedback_md": "Ok."})
    r = _post(
        prof_web,
        f"/ciclos/{ciclo.id}/corrigir/resumo",
        {"titulo": "Princípios da Administração", "conteudo_md": "LIMPE.", "perguntas": "O que é legalidade?\n\nE moralidade?", "no_id": str(c["nos"]["2"])},
    )
    assert "Resumo adicionado." in r.text and "O que é legalidade?" in r.text
    r = _post(prof_web, f"/editais/{eid}/ficha", {"conteudo_md": "Confunde princípios.", "versao": "0"})
    assert "Ficha do edital salva." in r.text
    assert "Nenhuma correção publicada" in aluno_web.get("/revisoes").text  # ainda invisível
    r = _post(prof_web, f"/ciclos/{ciclo.id}/corrigir/publicar", {"mensagem_geral_md": "Bom trabalho neste ciclo."})
    assert "Correção publicada." in r.text and "Bom trabalho neste ciclo." in r.text
    cor = db.query(Correcao).one()
    db.expire_all()
    assert db.get(Tentativa, disc.id).resultado == "acerto"

    # aluno: pendências no início, leitura da correção e resposta às perguntas
    r = aluno_web.get("/")
    assert "Correção do ciclo 1 publicada" in r.text and "2 pergunta(s) aberta(s)" in r.text
    r = aluno_web.get(f"/revisoes/{cor.id}")
    assert "<strong>art. 37</strong>" in r.text and "nota 80" in r.text and "Princípios da Administração" in r.text
    # o comentário que o aluno escreveu ao responder fica atrás do botão "Meu comentário"
    assert f'data-alternar="mc{objetiva.id}"' in r.text and "Meu comentário" in r.text
    assert re.search(rf'id="mc{objetiva.id}" hidden>.*?Você escreveu.*?não sei', r.text, re.S)
    assert "Comentário do aluno" in prof_web.get(f"/revisoes/{cor.id}").text
    assert "Correção do ciclo 1 publicada" not in aluno_web.get("/").text  # marcada como lida
    pergunta = db.query(PerguntaAberta).order_by(PerguntaAberta.id).first()
    r = _post(aluno_web, f"/perguntas/{pergunta.id}/responder", {"conteudo_md": "Só agir conforme a lei.", "voltar": f"/revisoes/{cor.id}"})
    assert "Resposta salva." in r.text and "Atualizar resposta" in r.text
    assert db.query(RespostaAberta).one().ciclo_id != ciclo.id
    assert "Confunde princípios." in aluno_web.get("/fichas").text

    # estatísticas e visão do aluno
    r = aluno_web.get(f"/editais/{eid}/estatisticas")
    assert "Matriz de confiança" in r.text and "Direito Administrativo" in r.text and re.search(r"<b>4</b><span>questões respondidas", r.text)
    assert aluno_web.get(f"/editais/{eid}/estatisticas?dias=7").status_code == 200
    assert aluno_web.get("/estatisticas", follow_redirects=False).headers["location"] == f"/editais/{eid}/estatisticas"
    r = prof_web.get(f"/editais/{eid}/aluno")
    assert "Erros recentes" in r.text and "corrigido" in r.text and "Estudo à noite." in r.text
    assert aluno_web.get(f"/editais/{eid}/aluno").status_code == 403

    # a pergunta aberta respondida é corrigida no ciclo seguinte; nas estatísticas, "Ver questão" mostra a que a nota se refere
    tempo.congelar(T0 + timedelta(days=16))
    resposta = db.query(RespostaAberta).one()
    ciclo2 = db.get(Ciclo, resposta.ciclo_id)
    prof_web.get(f"/ciclos/{ciclo2.id}/corrigir")
    _post(prof_web, f"/ciclos/{ciclo2.id}/corrigir/iniciar")
    _post(prof_web, f"/ciclos/{ciclo2.id}/corrigir/avaliacao", {"tipo": "resposta_aberta", "id": str(resposta.id), "nota": "60", "feedback_md": "Faltou a reserva legal."})
    r = _post(prof_web, f"/ciclos/{ciclo2.id}/corrigir/publicar", {"mensagem_geral_md": "Ciclo 2."})
    assert "Correção publicada." in r.text
    r = aluno_web.get(f"/editais/{eid}/estatisticas")
    assert f'data-alternar="pa{resposta.id}"' in r.text and "Ver questão" in r.text
    assert re.search(rf'id="pa{resposta.id}" hidden>.*?O que é legalidade\?.*?Só agir conforme a lei\..*?Faltou a reserva legal\.', r.text, re.S)
    assert re.search(r'href="/static/app\.css\?v=\d+"', r.text)  # o navegador não fica com o CSS antigo


def test_rest_de_correcao_e_fichas(cliente, db, nova_conta):
    c = _cenario(db, nova_conta)
    ta, tp, eid = auth(c["token_aluno"]), auth(c["token_prof"]), c["edital"].id
    s = cliente.post("/api/v1/sessoes", json={"edital_id": eid, "quantidade": 10}, headers=ta).json()
    for item in s["itens"]:
        q = item["questao"]
        cliente.post(f"/api/v1/sessoes/{s['id']}/respostas", json={"questao_id": q["id"], "resposta": "Redação" if q["tipo"] == "discursiva" else "E"}, headers=ta)
    r = cliente.post("/api/v1/resumos", json={"edital_id": eid, "no_id": c["nos"]["2"], "titulo": "T", "conteudo_md": "C"}, headers=ta)
    assert r.status_code == 201
    resumo_id = r.json()["id"]
    assert cliente.patch(f"/api/v1/resumos/{resumo_id}", json={"conteudo_md": "C2"}, headers=ta).json()["conteudo_md"] == "C2"

    tempo.congelar(T0 + timedelta(days=8))
    assert cliente.get("/api/v1/pendencias", headers=ta).json()["editais"][0]["ciclos_aguardando_correcao"][0]["numero"] == 1
    pend = cliente.get("/api/v1/pendencias", headers=tp).json()
    ciclo_id = pend["editais"][0]["ciclos_aguardando_correcao"][0]["id"]
    assert cliente.get(f"/api/v1/ciclos/{ciclo_id}/pacote", headers=ta).status_code == 403
    pacote = cliente.get(f"/api/v1/ciclos/{ciclo_id}/pacote", headers=tp).json()
    assert pacote["acertos_convictos_completos"] is False
    url_completo = f"/api/v1/ciclos/{ciclo_id}/pacote?acertos_convictos_completos=true"
    assert cliente.get(url_completo, headers=tp).json()["acertos_convictos_completos"] is True
    assert pacote["contagem"]["discursivas"] == 1 and len(pacote["resumos_do_aluno"]) == 1
    cor = cliente.post(f"/api/v1/ciclos/{ciclo_id}/correcao", json={}, headers=tp).json()
    assert cor["status"] == "em_elaboracao" and cor["faltando_avaliar"]["resumos"] == [resumo_id]
    erros = pacote["tentativas"]["erro_convicto"] + pacote["tentativas"]["acerto_convicto"]
    r = cliente.post(f"/api/v1/correcoes/{cor['id']}/comentarios", json={"comentarios": [{"tentativa_id": erros[0]["tentativa_id"], "texto_md": "Atenção."}]}, headers=tp)
    assert r.json() == {"salvos": 1}
    r = cliente.post(
        f"/api/v1/correcoes/{cor['id']}/avaliacoes",
        json={"avaliacoes": [{"tipo": "resumo", "id": resumo_id, "nota": 90}, {"tipo": "discursiva", "id": pacote["discursivas"][0]["tentativa_id"], "nota": 55, "feedback_md": "Raso."}]},
        headers=tp,
    )
    assert r.json() == {"resumo": 1, "resposta_aberta": 0, "discursiva": 1}
    r = cliente.post(f"/api/v1/correcoes/{cor['id']}/resumos-professor", json={"titulo": "R", "conteudo_md": "Texto", "perguntas": ["P1?"]}, headers=tp)
    assert r.status_code == 201 and len(r.json()["perguntas"]) == 1
    assert cliente.get("/api/v1/correcoes", headers=ta).json()["itens"] == []
    assert cliente.get(f"/api/v1/correcoes/{cor['id']}", headers=ta).status_code == 404
    r = cliente.post(f"/api/v1/correcoes/{cor['id']}/publicar", json={"mensagem_geral_md": "Fim."}, headers=tp)
    assert r.json()["status"] == "publicada"
    d = cliente.get(f"/api/v1/correcoes/{cor['id']}", headers=ta).json()
    assert d["mensagem_geral_md"] == "Fim." and d["avaliacoes"]["resumos"][0]["nota"] == 90
    pid = d["resumos_professor"][0]["perguntas"][0]["id"]
    r = cliente.post("/api/v1/respostas-abertas", json={"pergunta_id": pid, "conteudo_md": "Resposta"}, headers=ta)
    assert r.status_code == 200 and r.json()["editavel"] is True

    # fichas com concorrência otimista (409)
    f = cliente.get(f"/api/v1/alunos/{c['aluno'].id}/ficha", headers=tp).json()
    r = cliente.put(f"/api/v1/alunos/{c['aluno'].id}/ficha", json={"conteudo_md": "Do professor", "versao": f["versao"]}, headers=tp)
    assert r.json()["versao"] == 1
    r = cliente.put(f"/api/v1/alunos/{c['aluno'].id}/ficha", json={"conteudo_md": "Do aluno", "versao": 0}, headers=ta)
    assert r.status_code == 409 and r.json()["erro"] == "conflito_de_versao"
    assert cliente.put(f"/api/v1/editais/{eid}/ficha", json={"conteudo_md": "x", "versao": 0}, headers=ta).status_code == 403
    assert cliente.put(f"/api/v1/editais/{eid}/ficha", json={"conteudo_md": "x", "versao": 0}, headers=tp).status_code == 200
    est = cliente.get(f"/api/v1/editais/{eid}/estatisticas", headers=ta).json()
    assert est["desempenho"]["total"]["respondidas"] == 4 and est["notas"]["resumos"][0]["nota"] == 90
    assert len(cliente.get(f"/api/v1/editais/{eid}/ciclos", headers=tp).json()["itens"]) == 2
