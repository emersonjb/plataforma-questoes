from __future__ import annotations

from tests import fabrica
from tests.conftest import auth
from tests.test_questoes import PNG


def test_fluxo_rest_de_edital_questoes_e_assets(cliente, db, nova_conta):
    aluno, ta = nova_conta("aluno")
    prof, tp = nova_conta("professor")
    r = cliente.post("/api/v1/editais", json={"titulo": "Auditor", "arvore": fabrica.ARVORE}, headers=auth(ta))
    assert r.status_code == 201, r.text
    edital = r.json()
    eid = edital["id"]
    no = edital["arvore"][0]["filhos"][0]["id"]
    assert cliente.post("/api/v1/editais", json={"titulo": "X"}, headers=auth(tp)).status_code == 403

    r = cliente.post("/api/v1/pedidos", json={"edital_id": eid, "professor_login": prof.login}, headers=auth(ta))
    assert r.status_code == 201
    assert cliente.get("/api/v1/pedidos?status=pendente", headers=auth(tp)).json()["itens"][0]["id"] == r.json()["id"]
    assert cliente.post(f"/api/v1/pedidos/{r.json()['id']}/aceitar", headers=auth(tp)).json()["status"] == "aceito"

    r = cliente.post("/api/v1/assets", files={"arquivo": ("fig.png", PNG, "image/png")}, headers=auth(tp))
    assert r.status_code == 201, r.text
    asset = r.json()
    r = cliente.get(asset["url"], headers=auth(ta))
    assert r.content == PNG and r.headers["content-type"] == "image/png"
    assert cliente.get(asset["url"]).status_code == 401
    r = cliente.post("/api/v1/assets", files={"arquivo": ("x.svg", b"<svg/>", "image/png")}, headers=auth(tp))
    assert r.status_code == 422 and r.json()["erro"] == "mime_invalido"

    lote = {"questoes": [fabrica.ce(no, f"Veja ![f](asset:{asset['id']}) e \\(x^2\\)"), fabrica.me(no)]}
    assert cliente.post(f"/api/v1/editais/{eid}/questoes", json=lote, headers=auth(ta)).status_code == 403
    r = cliente.post(f"/api/v1/editais/{eid}/questoes", json=lote, headers=auth(tp))
    assert r.status_code == 201, r.text
    q1 = r.json()["itens"][0]
    assert q1["enunciado_md"].endswith("\\(x^2\\)")  # Markdown/TeX bruto, sem reescrita
    assert q1["assets"] == [asset]

    itens = cliente.get(f"/api/v1/editais/{eid}/questoes", headers=auth(ta)).json()["itens"]
    assert len(itens) == 2 and "gabarito" not in itens[0]
    itens = cliente.get(f"/api/v1/editais/{eid}/questoes?com_gabarito=true", headers=auth(ta)).json()["itens"]
    assert itens[0]["gabarito"] == "C"

    r = cliente.post(f"/api/v1/questoes/{q1['id']}/gabarito", json={"gabarito": "E", "motivo_md": "erro"}, headers=auth(tp))
    assert r.json()["gabarito"] == "E"
    r = cliente.post(f"/api/v1/questoes/{q1['id']}/anular", json={"motivo_md": "ambígua"}, headers=auth(tp))
    assert r.json()["anulada"] is True
    hist = cliente.get(f"/api/v1/questoes/{q1['id']}/historico", headers=auth(ta)).json()["itens"]
    assert [h["tipo"] for h in hist] == ["gabarito", "anulacao"]

    r = cliente.delete(f"/api/v1/editais/{eid}/nos/{no}", headers=auth(ta))
    assert r.status_code == 409 and r.json()["erro"] == "no_com_questoes"
    r = cliente.delete(f"/api/v1/editais/{eid}/nos/{no}?confirmar_remocao_classificacao=true", headers=auth(ta))
    assert r.json() == {"nos_removidos": 1, "questoes_afetadas": 2}

    outro, to = nova_conta("aluno")
    r = cliente.post(f"/api/v1/editais/{eid}/copiar", json={"ciclo_intervalo_dias": 3}, headers=auth(to))
    assert r.status_code == 201 and r.json()["aluno"]["id"] == outro.id and r.json()["professor"] is None
    busca = cliente.get(f"/api/v1/questoes/busca?texto=Qual&excluir_edital_id={eid}", headers=auth(tp)).json()["itens"]
    assert len(busca) == 1 and busca[0]["edital_id"] == r.json()["id"]
    meus = cliente.get("/api/v1/editais?meus=true", headers=auth(to)).json()["itens"]
    assert [e["id"] for e in meus] == [r.json()["id"]]
    assert len(cliente.get("/api/v1/editais", headers=auth(to)).json()["itens"]) == 2
