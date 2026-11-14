from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from app import tempo
from app.db.models import Recurso, Sessao, Tentativa
from app.services import editais
from tests import fabrica
from tests.conftest import auth
from tests.test_web_contas import csrf_de, entrar
from tests.test_web_editais import _com_senha, _post

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def _preparar(db, nova_conta, n=6):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    itens = [fabrica.me(c["nos"]["2"], f"Enunciado {i}") for i in range(n)] + [fabrica.ce(c["nos"]["1.1"], f"Assertiva {i}") for i in range(n)]
    c["questoes"] = fabrica.criar_questoes(db, c["professor"], c["edital"], itens)
    c["senha"] = _com_senha(db, c["aluno"])
    return c


def test_fluxo_web_de_sessao_aberta(cliente, db, nova_conta):
    c = _preparar(db, nova_conta)
    entrar(cliente, c["aluno"].login, c["senha"])
    assert "Estudar" in cliente.get("/").text
    r = cliente.get("/estudar")
    assert "Direito Administrativo" in r.text and 'name="quantidade"' in r.text

    r = _post(cliente, "/estudar", {"edital_id": str(c["edital"].id), "quantidade": "3", "nos": str(c["nos"]["2"])})
    sessao = db.query(Sessao).one()
    assert r.url.path == f"/sessoes/{sessao.id}" and "Responder" in r.text
    assert "correta" not in r.text and "Gabarito" not in r.text  # nada de gabarito antes da resposta
    qid = int(re.search(r'name="questao_id" value="(\d+)"', r.text).group(1))

    r = _post(cliente, f"/sessoes/{sessao.id}/responder", {"questao_id": str(qid)})
    assert "Escolha uma resposta" in r.text
    r = _post(
        cliente,
        f"/sessoes/{sessao.id}/responder",
        {"questao_id": str(qid), "resposta": "A", "duvidosa": "on", "comentario": "chute", "tempo_gasto_s": "37"},
    )
    t = db.query(Tentativa).one()
    assert (t.resposta, t.resultado, t.duvidosa, t.tempo_gasto_s) == ("A", "erro", True, 37)
    assert 'class="alternativa correta"' in r.text and "sua resposta" in r.text and "Próxima questão" in r.text

    r = _post(cliente, "/recursos", {"questao_id": str(qid), "texto_md": "A alternativa A também está certa", "sessao_id": str(sessao.id), "voltar": f"/sessoes/{sessao.id}?q={qid}"})
    assert "Recurso aberto" in r.text and "A alternativa A também está certa" in r.text
    assert db.query(Recurso).one().tentativa_id == t.id

    # responde o restante e continua
    for _ in range(2):
        r = cliente.get(f"/sessoes/{sessao.id}")
        proxima = re.search(r'name="questao_id" value="(\d+)"', r.text).group(1)
        _post(cliente, f"/sessoes/{sessao.id}/responder", {"questao_id": proxima, "resposta": "B"})
    r = cliente.get(f"/sessoes/{sessao.id}")
    assert "Lote concluído" in r.text and "Continuar com mais questões" in r.text
    r = _post(cliente, f"/sessoes/{sessao.id}/continuar")
    assert "Responder" in r.text
    db.expire_all()
    assert len(db.get(Sessao, sessao.id).itens) == 6
    r = _post(cliente, f"/sessoes/{sessao.id}/encerrar")
    assert "Sessão encerrada" in r.text

    # o professor vê a sessão e responde ao recurso
    prof = cliente.__class__(cliente.app)
    senha = _com_senha(db, c["professor"])
    entrar(prof, c["professor"].login, senha)
    assert "A alternativa A também está certa" in prof.get("/recursos").text
    rid = db.query(Recurso).one().id
    r = _post(prof, f"/recursos/{rid}/responder", {"decisao": "deferido_gabarito", "novo_gabarito": "A", "resposta_md": "Tem razão."})
    assert "Recurso respondido." in r.text
    db.expire_all()
    assert db.query(Tentativa).filter_by(questao_id=qid).one().resultado == "acerto"
    assert "Tem razão." in cliente.get("/recursos").text


def test_fluxo_web_de_revisao_de_erros(cliente, db, nova_conta):
    c = _preparar(db, nova_conta)
    entrar(cliente, c["aluno"].login, c["senha"])
    r = _post(cliente, "/revisar", {"edital_id": str(c["edital"].id)})
    assert "Nenhuma revisão vencida" in r.text
    _post(cliente, "/estudar", {"edital_id": str(c["edital"].id), "quantidade": "2", "nos": str(c["nos"]["1.1"])})
    sessao = db.query(Sessao).one()
    for item in sessao.itens:
        errada = "E" if item.questao.gabarito == "C" else "C"
        _post(cliente, f"/sessoes/{sessao.id}/responder", {"questao_id": str(item.questao_id), "resposta": errada})
    tempo.congelar(T0 + timedelta(days=2))
    r = cliente.get(f"/revisar?edital_id={c['edital'].id}")
    assert re.search(r"<b>2</b><span>vencidas agora", r.text)
    r = _post(cliente, "/revisar", {"edital_id": str(c["edital"].id)})
    assert "Revisão de erros" in r.text and "revisão" in r.text and "Responder" in r.text


def test_fluxo_web_de_simulado_com_autosave(cliente, db, nova_conta):
    c = _preparar(db, nova_conta)
    editais.atualizar(db, c["aluno"], c["edital"].id, {"regras_simulado": {"total_questoes": 5, "duracao_min": 30}})
    db.commit()
    entrar(cliente, c["aluno"].login, c["senha"])
    assert "5 questões · 30 min" in cliente.get("/simulados").text
    r = _post(cliente, "/simulados", {"edital_id": str(c["edital"].id)})
    sessao = db.query(Sessao).one()
    assert r.url.path == f"/simulados/{sessao.id}" and 'data-restante="1800"' in r.text
    assert "correta" not in r.text and "Gabarito" not in r.text
    assert "simulado em andamento" in _post(cliente, "/simulados", {"edital_id": str(c["edital"].id)}).text

    itens = sessao.itens
    htmx = {"HX-Request": "true", "X-CSRF-Token": csrf_de(cliente)}
    q0 = itens[0].questao
    certa = q0.gabarito
    r = cliente.post(f"/simulados/{sessao.id}/rascunho", data={"questao_id": str(q0.id), "resposta": certa, "duvidosa": "on", "comentario": "acho"}, headers=htmx)
    assert r.status_code == 200 and "Salvo" in r.text and "1/5 respondidas" in r.text
    assert db.query(Tentativa).count() == 0  # nada consolidado antes do envio
    # navegação sem JS: salva e vai para a próxima
    q1 = itens[1].questao
    r = _post(cliente, f"/simulados/{sessao.id}/rascunho", {"questao_id": str(q1.id), "resposta": "", "n": "2", "ir_para": "3"})
    assert r.url.query == b"n=3"
    r = cliente.get(f"/simulados/{sessao.id}?n=1")
    assert "checked" in r.text and ">acho</textarea>" in r.text and 'class="respondida duvidosa atual"' in r.text

    tempo.congelar(T0 + timedelta(minutes=10))
    r = _post(cliente, f"/simulados/{sessao.id}/enviar")
    assert "Simulado enviado." in r.text and "Resultado do simulado" in r.text and "Por tema" in r.text
    db.expire_all()
    s = db.get(Sessao, sessao.id)
    assert s.status == "encerrada" and (s.resultado["acertos"], s.resultado["brancos"]) == (1, 4)
    assert db.query(Tentativa).count() == 5 and "tempo: 0h10" in r.text
    r = _post(cliente, "/recursos", {"questao_id": str(q1.id), "texto_md": "Questão mal formulada", "sessao_id": str(s.id), "voltar": f"/simulados/{s.id}"})
    assert "Recurso aberto" in r.text and "Questão mal formulada" in r.text
    assert "1 acertos" in cliente.get("/simulados").text


def test_simulado_expira_e_htmx_redireciona(cliente, db, nova_conta):
    c = _preparar(db, nova_conta)
    editais.atualizar(db, c["aluno"], c["edital"].id, {"regras_simulado": {"total_questoes": 4, "duracao_min": 30}})
    db.commit()
    entrar(cliente, c["aluno"].login, c["senha"])
    _post(cliente, "/simulados", {"edital_id": str(c["edital"].id)})
    sessao = db.query(Sessao).one()
    tempo.congelar(T0 + timedelta(minutes=31))
    r = cliente.post(
        f"/simulados/{sessao.id}/rascunho",
        data={"questao_id": str(sessao.itens[0].questao_id), "resposta": "C"},
        headers={"HX-Request": "true", "X-CSRF-Token": csrf_de(cliente)},
    )
    assert r.status_code == 204 and r.headers["HX-Redirect"] == f"/simulados/{sessao.id}"
    r = cliente.get(f"/simulados/{sessao.id}")
    assert "encerrado por tempo" in r.text
    db.expire_all()
    assert db.get(Sessao, sessao.id).status == "expirada"


def test_rest_de_estudo(cliente, db, nova_conta):
    c = _preparar(db, nova_conta)
    ta, tp = auth(c["token_aluno"]), auth(c["token_prof"])
    eid = c["edital"].id
    assert cliente.post("/api/v1/sessoes", json={"edital_id": eid}, headers=tp).status_code == 403
    r = cliente.post("/api/v1/sessoes", json={"edital_id": eid, "tipo": "aberta", "quantidade": 2}, headers=ta)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["total"] == 2 and "gabarito" not in s["itens"][0]["questao"]
    q = s["itens"][0]["questao"]
    errada = "C" if q["tipo"] == "multipla_escolha" else "X"
    r = cliente.post(f"/api/v1/sessoes/{s['id']}/respostas", json={"questao_id": q["id"], "resposta": "ZZ"}, headers=ta)
    assert r.status_code == 422
    r = cliente.post(f"/api/v1/sessoes/{s['id']}/respostas", json={"questao_id": q["id"], "resposta": "A" if errada == "C" else "C", "duvidosa": True}, headers=ta)
    assert r.status_code == 200 and r.json()["gabarito"] and r.json()["resultado"] in ("acerto", "erro")
    assert cliente.get(f"/api/v1/sessoes/{s['id']}", headers=tp).json()["respondidas"] == 1  # professor vinculado lê
    r = cliente.post(f"/api/v1/sessoes/{s['id']}/continuar", json={"quantidade": 3}, headers=ta)
    assert r.json()["acrescentadas"] == 3 and r.json()["sessao"]["total"] == 5
    assert cliente.post(f"/api/v1/sessoes/{s['id']}/encerrar", headers=ta).json()["status"] == "encerrada"
    r = cliente.post("/api/v1/recursos", json={"questao_id": q["id"], "texto_md": "Discordo"}, headers=ta)
    assert r.status_code == 201
    pend = cliente.get("/api/v1/recursos?status=pendente", headers=tp).json()["itens"]
    assert pend[0]["questao"]["id"] == q["id"] and pend[0]["texto_md"] == "Discordo"
    r = cliente.post(f"/api/v1/recursos/{pend[0]['id']}/responder", json={"decisao": "indeferido", "resposta_md": "Mantido."}, headers=tp)
    assert r.json()["status"] == "indeferido"
    fila = cliente.get(f"/api/v1/editais/{eid}/revisoes", headers=ta).json()
    assert set(fila) >= {"total", "vencidas", "proximos_7_dias", "cartoes"}

    # simulado via REST
    editais.atualizar(db, c["aluno"], eid, {"regras_simulado": {"total_questoes": 4, "duracao_min": 30}})
    db.commit()
    sim = cliente.post("/api/v1/sessoes", json={"edital_id": eid, "tipo": "simulado"}, headers=ta).json()
    assert sim["tipo"] == "simulado" and sim["restante_s"] == 1800 and "gabarito" not in sim["itens"][0]["questao"]
    r = cliente.post(f"/api/v1/sessoes/{sim['id']}/respostas", json={"questao_id": sim["itens"][0]["questao"]["id"], "resposta": None}, headers=ta)
    assert r.json()["respondidas"] == 0
    fim = cliente.post(f"/api/v1/sessoes/{sim['id']}/encerrar", headers=ta).json()
    assert fim["status"] == "encerrada" and fim["resultado"]["brancos"] == 4 and "gabarito" in fim["itens"][0]["questao"]
