"""REST do chat e dos materiais (SPEC §8): idempotência, ordem, privacidade e download seguro."""
from __future__ import annotations

from datetime import UTC, datetime

from app import tempo
from tests import fabrica
from tests.conftest import auth

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def test_mensagens_pela_rest(cliente, db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    eid, ha, hp = c["edital"].id, auth(c["token_aluno"]), auth(c["token_prof"])
    url = f"/api/v1/editais/{eid}/mensagens"

    r = cliente.post(url, json={"conteudo_md": "Dúvida", "chave_idempotencia": "k1"}, headers=ha)
    assert r.status_code == 201 and r.json()["numero"] == 1 and r.json()["origem"] == "agente"
    r = cliente.post(url, json={"conteudo_md": "Dúvida", "chave_idempotencia": "k1"}, headers=ha)
    assert r.status_code == 200 and r.json()["nova"] is False
    r = cliente.post(url, json={"conteudo_md": "Outra", "chave_idempotencia": "k1"}, headers=ha)
    assert r.status_code == 409 and r.json()["erro"] == "chave_reutilizada"
    r = cliente.post(url, json={"conteudo_md": "Resposta", "chave_idempotencia": "p1"}, headers=hp)
    assert r.status_code == 409 and r.json()["erro"] == "fora_de_ordem"
    r = cliente.post(url, json={"conteudo_md": "Resposta", "chave_idempotencia": "p1", "em_resposta_a": 1}, headers=hp)
    assert r.status_code == 201 and r.json()["em_resposta_a"] == 1

    resumo = cliente.get(f"/api/v1/editais/{eid}/chat", headers=hp).json()
    assert resumo["conversa_aberta"]["numero"] == 1 and resumo["em_resposta_a_esperado"] is None
    assert [m["numero"] for m in resumo["mensagens"]] == [1, 2]
    pagina = cliente.get(url, params={"limite": 1}, headers=ha).json()
    assert [m["numero"] for m in pagina["itens"]] == [2] and pagina["antes_de"] == 2
    conversa_id = resumo["conversa_aberta"]["id"]
    assert cliente.post(f"/api/v1/conversas/{conversa_id}/tratar", headers=hp).json()["erro"] == "conversa_aberta"
    assert cliente.post(f"/api/v1/conversas/{conversa_id}/encerrar", headers=ha).json()["status"] == "encerrada"
    assert cliente.post(f"/api/v1/conversas/{conversa_id}/tratar", headers=ha).status_code == 403
    assert cliente.post(f"/api/v1/conversas/{conversa_id}/tratar", headers=hp).json()["status"] == "tratada"
    assert [x["numero"] for x in cliente.get(f"/api/v1/editais/{eid}/conversas", headers=ha).json()["itens"]] == [1]

    _, outro = nova_conta("aluno")
    _, admin = nova_conta("admin")
    for h in (auth(outro), auth(admin)):
        assert cliente.get(f"/api/v1/editais/{eid}/chat", headers=h).status_code == 403
        assert cliente.post(url, json={"conteudo_md": "x", "chave_idempotencia": "z"}, headers=h).status_code == 403


def test_materiais_pela_rest_sempre_como_download(cliente, db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    eid, ha, hp = c["edital"].id, auth(c["token_aluno"]), auth(c["token_prof"])
    url = f"/api/v1/editais/{eid}/materiais"
    html = b"<html><script>alert(document.cookie)</script></html>"

    r = cliente.post(url, data={"nome": "Página", "descricao_md": "Teste"}, files={"arquivo": ("pagina.html", html, "text/html")}, headers=hp)
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert cliente.post(url, data={"nome": "x"}, files={"arquivo": ("x.txt", b"x")}, headers=ha).status_code == 403

    baixado = cliente.get(f"/api/v1/materiais/{mid}/arquivo", headers=ha)
    assert baixado.status_code == 200 and baixado.content == html
    assert baixado.headers["content-type"] == "application/octet-stream"
    assert baixado.headers["content-disposition"] == 'attachment; filename="pagina.html"'
    assert baixado.headers["x-content-type-options"] == "nosniff"

    r = cliente.post(url, data={"nome": "Acentos"}, files={"arquivo": ("Ação física.pdf", b"%PDF")}, headers=hp)
    acentos = cliente.get(f"/api/v1/materiais/{r.json()['id']}/arquivo", headers=ha)
    assert acentos.headers["content-disposition"] == "attachment; filename*=utf-8''A%C3%A7%C3%A3o%20f%C3%ADsica.pdf"

    _, outro = nova_conta("aluno")
    assert cliente.get(f"/api/v1/materiais/{mid}/arquivo", headers=auth(outro)).status_code == 403
    assert cliente.get(f"/api/v1/materiais/{mid}/arquivo").status_code == 401

    assert cliente.patch(f"/api/v1/materiais/{mid}", json={"nome": "Página de teste"}, headers=hp).json()["nome"] == "Página de teste"
    assert cliente.delete(f"/api/v1/materiais/{mid}", headers=hp).json() == {"id": mid, "removido": True}
    assert cliente.get(f"/api/v1/materiais/{mid}/arquivo", headers=ha).status_code == 404
    assert [m["nome"] for m in cliente.get(url, headers=ha).json()["itens"]] == ["Acentos"]

    _, admin = nova_conta("admin")
    cliente.patch("/api/v1/admin/config", json={"material_max_mb": 1}, headers=auth(admin))
    r = cliente.post(url, data={"nome": "Grande"}, files={"arquivo": ("g.bin", b"x" * (1024 * 1024 + 1))}, headers=hp)
    assert r.status_code == 422 and r.json()["erro"] == "arquivo_grande"

    prep = cliente.post(f"{url}/preparar", json={"nome": "Depois", "nome_arquivo": "depois.txt"}, headers=hp).json()
    assert cliente.post(prep["url_envio"], files={"arquivo": ("d.txt", b"x" * (1024 * 1024 + 1))}).json()["erro"] == "arquivo_grande"
    assert cliente.post(prep["url_envio"], files={"arquivo": ("d.txt", b"ok")}).json()["status"] == "disponivel"


def test_atividade_recente_pela_rest(cliente, db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    url = f"/api/v1/editais/{c['edital'].id}/atividade-recente"
    assert cliente.get(url, headers=auth(c["token_prof"])).json()["tentativas"] == []
    assert cliente.get(url, headers=auth(c["token_aluno"])).status_code == 403
