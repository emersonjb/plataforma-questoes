from __future__ import annotations

import re


def csrf_de(cliente) -> str:
    """Obtém o token CSRF (cookie) carregando uma página pública."""
    if "csrf" not in cliente.cookies:
        cliente.get("/entrar")
    return cliente.cookies["csrf"]


def entrar(cliente, login: str, senha: str):
    return cliente.post(
        "/entrar", data={"login": login, "senha": senha, "csrf": csrf_de(cliente)}, follow_redirects=False
    )


def test_inicio_exige_login(cliente):
    r = cliente.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/entrar")


def test_login_logout_e_csrf(cliente, nova_conta):
    nova_conta("aluno", login="bia", senha="senha-da-bia-1")
    r = cliente.post("/entrar", data={"login": "bia", "senha": "senha-da-bia-1"})
    assert r.status_code == 403  # sem CSRF
    assert entrar(cliente, "bia", "errada").status_code == 401
    r = entrar(cliente, "bia", "senha-da-bia-1")
    assert r.status_code == 303 and "sessao" in cliente.cookies
    assert "Bia" in cliente.get("/").text
    cliente.post("/sair", data={"csrf": csrf_de(cliente)})
    assert cliente.get("/", follow_redirects=False).status_code == 303


def test_cadastro_web_mostra_token_uma_vez(cliente):
    r = cliente.post(
        "/cadastro",
        data={"papel": "aluno", "login": "leo", "nome_exibicao": "Léo", "senha": "senha-do-leo-1", "csrf": csrf_de(cliente)},
    )
    assert r.status_code == 200 and re.search(r"cq_[\w-]{20,}", r.text)
    assert cliente.get("/conta").status_code == 200


def test_troca_de_senha_mantem_sessao_atual_e_derruba_as_outras(cliente, nova_conta):
    from fastapi.testclient import TestClient

    nova_conta("aluno", login="bia", senha="senha-da-bia-1")
    outro = TestClient(cliente.app)
    entrar(cliente, "bia", "senha-da-bia-1")
    entrar(outro, "bia", "senha-da-bia-1")
    r = cliente.post(
        "/conta/senha",
        data={"atual": "senha-da-bia-1", "nova": "senha-nova-456", "csrf": csrf_de(cliente)},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert cliente.get("/conta").status_code == 200
    assert outro.get("/conta", follow_redirects=False).status_code == 303


def test_admin_web(cliente, nova_conta):
    nova_conta("admin", login="raiz", senha="senha-admin-123")
    aluno, _ = nova_conta("aluno", login="bia", senha="senha-da-bia-1")
    entrar(cliente, "bia", "senha-da-bia-1")
    assert cliente.get("/admin/contas").status_code == 403
    cliente.cookies.delete("sessao")
    entrar(cliente, "raiz", "senha-admin-123")
    assert "bia" in cliente.get("/admin/contas").text
    r = cliente.post(f"/admin/contas/{aluno.id}", data={"acao": "desativar", "csrf": csrf_de(cliente)})
    assert "desativada" in r.text
    r = cliente.post("/admin/convites", data={"validade_dias": "7", "csrf": csrf_de(cliente)})
    assert "Convite criado" in r.text
    r = cliente.post(
        "/admin/config",
        data={
            "variacao_simulado_pct": "20",
            "fsrs_retencao_desejada": "0,85",
            "fuso_horario": "America/Recife",
            "csrf": csrf_de(cliente),
        },
    )
    assert 'value="America/Recife"' in r.text and "checked" not in r.text
