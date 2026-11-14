from __future__ import annotations

from datetime import timedelta

import pytest

from app.services import config_global, contas
from app.services.erros import Conflito, Invalido, NaoAutenticado, SemPermissao
from app.tempo import agora
from tests.conftest import auth


def test_cadastro_devolve_token_utilizavel(db):
    conta, token = contas.cadastrar(db, papel="professor", login="Prof-Ana", nome_exibicao="Ana")
    assert conta.login == "prof-ana" and conta.senha_hash is None
    assert token.startswith("cq_")
    assert contas.autenticar_token(db, token).id == conta.id


def test_cadastro_rejeita_login_duplicado_e_papel_admin(db):
    contas.cadastrar(db, papel="aluno", login="joao", nome_exibicao="João")
    with pytest.raises(Conflito):
        contas.cadastrar(db, papel="aluno", login="joao", nome_exibicao="Outro")
    with pytest.raises(Invalido):
        contas.cadastrar(db, papel="admin", login="raiz", nome_exibicao="Raiz")


def test_cadastro_fechado_exige_convite_de_uso_unico(db, nova_conta):
    admin, _ = nova_conta("admin")
    config_global.alterar(db, admin, {"cadastro_aberto": False})
    with pytest.raises(SemPermissao):
        contas.cadastrar(db, papel="aluno", login="maria", nome_exibicao="Maria")
    convite, codigo = contas.criar_convite(db, admin)
    conta, _ = contas.cadastrar(db, papel="professor", login="maria", nome_exibicao="Maria", codigo_convite=codigo)
    assert convite.usado_por == conta.id and convite.usado_em is not None
    with pytest.raises(SemPermissao):
        contas.cadastrar(db, papel="aluno", login="jose", nome_exibicao="José", codigo_convite=codigo)


def test_convite_expirado(db, nova_conta):
    admin, _ = nova_conta("admin")
    config_global.alterar(db, admin, {"cadastro_aberto": False})
    _, codigo = contas.criar_convite(db, admin, agora() + timedelta(days=1))
    from app import tempo

    tempo.congelar(agora() + timedelta(days=2))
    with pytest.raises(SemPermissao):
        contas.cadastrar(db, papel="aluno", login="maria", nome_exibicao="Maria", codigo_convite=codigo)


def test_token_revogado_e_conta_desativada_param_de_funcionar(db, nova_conta):
    admin, _ = nova_conta("admin")
    conta, token = nova_conta("aluno")
    registro, outro = contas.criar_token(db, conta, "segundo")
    contas.revogar_token(db, conta, registro.id)
    with pytest.raises(NaoAutenticado):
        contas.autenticar_token(db, outro)
    contas.alterar_conta(db, admin, conta.id, ativa=False)
    with pytest.raises(NaoAutenticado):
        contas.autenticar_token(db, token)


def test_senha(db, nova_conta):
    conta, _ = nova_conta("aluno", senha="senha-inicial-1")
    assert contas.autenticar_senha(db, conta.login, "senha-inicial-1").id == conta.id
    with pytest.raises(NaoAutenticado):
        contas.autenticar_senha(db, conta.login, "errada")
    with pytest.raises(SemPermissao):
        contas.definir_senha(db, conta, "nova-senha-123", "errada")
    contas.definir_senha(db, conta, "nova-senha-123", "senha-inicial-1")
    assert contas.autenticar_senha(db, conta.login, "nova-senha-123")


# --------------------------------------------------------------------------- REST


def test_api_cadastro_eu_e_tokens(cliente):
    r = cliente.post("/api/v1/cadastro", json={"papel": "aluno", "login": "bia", "nome_exibicao": "Bia"})
    assert r.status_code == 201, r.text
    token = r.json()["token"]
    assert cliente.get("/api/v1/eu", headers=auth(token)).json()["login"] == "bia"

    r = cliente.post("/api/v1/tokens", json={"nome": "notebook"}, headers=auth(token))
    assert r.status_code == 201 and r.json()["token"].startswith("cq_")
    novo_id = r.json()["id"]
    itens = cliente.get("/api/v1/tokens", headers=auth(token)).json()["itens"]
    assert {t["nome"] for t in itens} == {"inicial", "notebook"}
    assert all("token" not in t and "hash" not in t for t in itens)
    assert cliente.delete(f"/api/v1/tokens/{novo_id}", headers=auth(token)).status_code == 204


def test_api_erros_no_formato_padrao(cliente):
    r = cliente.get("/api/v1/eu")
    assert r.status_code == 401 and r.json()["erro"] == "nao_autenticado"
    r = cliente.get("/api/v1/eu", headers=auth("cq_invalido"))
    assert r.status_code == 401 and set(r.json()) == {"erro", "mensagem"}
    r = cliente.post("/api/v1/cadastro", json={"papel": "admin", "login": "x", "nome_exibicao": "x"})
    assert r.status_code == 422 and r.json()["erro"] == "invalido"
    assert cliente.get("/api/v1/nao-existe").json()["erro"] == "nao_encontrado"


def test_api_admin_restrito(cliente, nova_conta):
    _, token_aluno = nova_conta("aluno")
    _, token_admin = nova_conta("admin")
    assert cliente.get("/api/v1/admin/config", headers=auth(token_aluno)).status_code == 403
    r = cliente.patch("/api/v1/admin/config", json={"cadastro_aberto": False}, headers=auth(token_admin))
    assert r.status_code == 200 and r.json()["cadastro_aberto"] is False
    r = cliente.patch("/api/v1/admin/config", json={"fuso_horario": "Marte/Olympus"}, headers=auth(token_admin))
    assert r.status_code == 422
    r = cliente.post("/api/v1/cadastro", json={"papel": "aluno", "login": "zeca", "nome_exibicao": "Zé"})
    assert r.status_code == 403 and r.json()["erro"] == "convite_obrigatorio"
    codigo = cliente.post("/api/v1/admin/convites", json={}, headers=auth(token_admin)).json()["codigo"]
    r = cliente.post(
        "/api/v1/cadastro", json={"papel": "aluno", "login": "zeca", "nome_exibicao": "Zé", "codigo_convite": codigo}
    )
    assert r.status_code == 201


def test_openapi_disponivel(cliente):
    r = cliente.get("/api/v1/openapi.json")
    assert r.status_code == 200 and "/cadastro" in r.json()["paths"]
