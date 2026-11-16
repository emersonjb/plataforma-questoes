"""REST das listas de fixação (SPEC §8)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app import tempo
from tests import fabrica
from tests.conftest import auth

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def test_listas_pela_rest(cliente, db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    eid, ha, hp = c["edital"].id, auth(c["token_aluno"]), auth(c["token_prof"])
    qs = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], f"A{i}") for i in range(3)])
    ids = [q.id for q in qs]

    r = cliente.post(f"/api/v1/editais/{eid}/listas", json={"titulo": "Atos", "questoes": ids}, headers=hp)
    assert r.status_code == 201 and r.json()["avisos"] == [] and r.json()["lista"]["situacao"] == "a_fazer"
    lid = r.json()["lista"]["id"]
    assert cliente.post(f"/api/v1/editais/{eid}/listas", json={"titulo": "X", "questoes": ids}, headers=ha).status_code == 403
    assert [x["id"] for x in cliente.get(f"/api/v1/editais/{eid}/listas", headers=ha).json()["itens"]] == [lid]
    detalhe = cliente.get(f"/api/v1/listas/{lid}", headers=ha).json()
    assert [x["questao"]["id"] for x in detalhe["questoes"]] == ids and "gabarito" not in detalhe["questoes"][0]["questao"]
    assert "gabarito" in cliente.get(f"/api/v1/listas/{lid}", headers=hp).json()["questoes"][0]["questao"]

    s = cliente.post(f"/api/v1/listas/{lid}/iniciar", headers=ha).json()
    assert s["tipo"] == "fixacao" and s["total"] == 3
    assert cliente.post(f"/api/v1/sessoes/{s['id']}/encerrar", headers=ha).status_code == 422
    for q in qs:
        r = cliente.post(f"/api/v1/sessoes/{s['id']}/respostas", json={"questao_id": q.id, "resposta": "C"}, headers=ha)
        assert r.status_code == 200, r.text
    execucao = cliente.get(f"/api/v1/listas/{lid}", headers=hp).json()["execucoes"][0]
    assert execucao["status"] == "concluida" and execucao["placar"]["acertos"] == 3
    assert cliente.post(f"/api/v1/listas/{lid}/iniciar", headers=ha).json()["erro"] == "lista_concluida"

    assert cliente.patch(f"/api/v1/listas/{lid}", json={"questoes": ids[:1]}, headers=hp).json()["erro"] == "lista_comecada"
    assert cliente.delete(f"/api/v1/listas/{lid}", headers=hp).status_code == 409
    tempo.congelar(T0 + timedelta(days=22))
    r = cliente.post(f"/api/v1/listas/{lid}/reabrir", headers=hp).json()
    assert r["execucao"]["numero"] == 2 and r["dias_desde_a_conclusao_anterior"] == 22
    assert cliente.post(f"/api/v1/listas/{lid}/reabrir", headers=ha).status_code == 403
    arq = cliente.patch(f"/api/v1/listas/{lid}", json={"arquivada": True}, headers=hp).json()["lista"]
    assert arq["situacao"] == "arquivada"

    _, outro = nova_conta("aluno")
    assert cliente.get(f"/api/v1/listas/{lid}", headers=auth(outro)).status_code == 403
    assert cliente.get(f"/api/v1/editais/{eid}/listas", headers=auth(outro)).status_code == 403
