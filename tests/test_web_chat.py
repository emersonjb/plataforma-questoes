"""Web do chat e dos materiais (SPEC §7): envio, atualização periódica, avisos, encerrar, tratar e download."""
from __future__ import annotations

import re
from datetime import UTC, datetime

from app import tempo
from app.db.models import Material, Mensagem
from app.services import chat
from tests import fabrica
from tests.test_web_contas import entrar
from tests.test_web_editais import _com_senha, _post, csrf_de

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


def _logados(cliente, db, c):
    aluno_web, prof_web = cliente, cliente.__class__(cliente.app)
    entrar(aluno_web, c["aluno"].login, _com_senha(db, c["aluno"]))
    entrar(prof_web, c["professor"].login, _com_senha(db, c["professor"]))
    return aluno_web, prof_web


def _chave(html: str) -> str:
    return re.search(r'name="chave" value="([^"]+)"', html).group(1)


def test_fluxo_web_do_chat(cliente, db, nova_conta):
    tempo.congelar(T0)
    c = fabrica.cenario(db, nova_conta)
    eid = c["edital"].id
    aluno_web, prof_web = _logados(cliente, db, c)

    pagina = aluno_web.get(f"/editais/{eid}/conversa")
    assert pagina.status_code == 200 and "Nenhuma mensagem ainda" in pagina.text and "every 15s" in pagina.text
    assert f'href="/editais/{eid}/conversa"' in aluno_web.get(f"/editais/{eid}").text  # aba Conversa

    # o aluno escreve pelo site; o clique duplo não duplica
    chave = _chave(pagina.text)
    r = _post(aluno_web, f"/editais/{eid}/conversa", {"conteudo_md": "Dúvida sobre \\(x^2\\)", "chave": chave})
    assert "Dúvida sobre" in r.text and "Conversa 1" in r.text
    _post(aluno_web, f"/editais/{eid}/conversa", {"conteudo_md": "Dúvida sobre \\(x^2\\)", "chave": chave})
    assert db.query(Mensagem).count() == 1
    r = _post(aluno_web, f"/editais/{eid}/conversa", {"conteudo_md": "   ", "chave": "outra"})
    assert r.status_code == 400 and "A mensagem está vazia" in r.text

    # o professor vê a pendência no início, responde pelo site com anexo
    inicio = prof_web.get("/")
    assert "1 mensagem sem resposta" in inicio.text
    pagina = prof_web.get(f"/editais/{eid}/conversa")
    assert "Anexar material" in pagina.text
    r = prof_web.post(
        f"/editais/{eid}/conversa",
        data={"conteudo_md": "Segue um resumo.", "chave": _chave(pagina.text), "nome_material": "Resumo", "csrf": csrf_de(prof_web)},
        files={"arquivo": ("resumo.pdf", b"%PDF-1.4 resumo", "application/pdf")},
    )
    assert r.status_code == 200 and "Segue um resumo." in r.text and "resumo.pdf" in r.text
    material = db.query(Material).one()

    # o aluno vê o aviso no início; ao abrir a conversa, o aviso some
    assert 'Ler <span class="grifo">1 mensagem nova</span> do professor' in aluno_web.get("/").text
    fragmento = aluno_web.get(f"/editais/{eid}/conversa/atual", headers={"HX-Request": "true"})
    assert "Segue um resumo." in fragmento.text and "<html" not in fragmento.text
    assert 'mensagem nova</span> do professor' not in aluno_web.get("/").text

    # mensagem registrada pelo agente aparece com a marca "via agente"
    chat.registrar(db, c["aluno"], eid, "Pelo agente", "ag-1", "agente")
    db.commit()
    assert "via agente" in aluno_web.get(f"/editais/{eid}/conversa").text

    # download sempre como anexo, também pela web
    baixado = aluno_web.get(f"/materiais/{material.id}/baixar")
    assert baixado.content == b"%PDF-1.4 resumo" and baixado.headers["content-disposition"].startswith("attachment")
    assert baixado.headers["x-content-type-options"] == "nosniff" and baixado.headers["content-type"] == "application/octet-stream"

    # o aluno encerra; o professor trata
    conversa = chat.conversa_aberta(db, eid)
    r = _post(aluno_web, f"/conversas/{conversa.id}/encerrar")
    assert "Conversa 1 encerrada." in r.text and "Sua mensagem abre uma nova conversa." in r.text
    assert "1 conversa a tratar" in prof_web.get("/").text
    assert _post(aluno_web, f"/conversas/{conversa.id}/tratar").status_code == 403
    r = _post(prof_web, f"/conversas/{conversa.id}/tratar")
    assert "marcada como tratada" in r.text
    assert "conversa a tratar" not in prof_web.get("/").text

    # hub de conversas e privacidade
    assert c["edital"].titulo in aluno_web.get("/conversas").text
    outro, _ = nova_conta("aluno")
    outro_web = cliente.__class__(cliente.app)
    entrar(outro_web, outro.login, _com_senha(db, outro))
    assert outro_web.get(f"/editais/{eid}/conversa").status_code == 403
    assert outro_web.get(f"/materiais/{material.id}/baixar").status_code == 403


def test_area_de_materiais_e_parametro_do_admin(cliente, db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    eid = c["edital"].id
    aluno_web, prof_web = _logados(cliente, db, c)
    assert "Enviar material" not in aluno_web.get(f"/editais/{eid}/materiais").text
    r = prof_web.post(
        f"/editais/{eid}/materiais",
        data={"nome": "Mapa", "descricao_md": "Mapa **mental**", "csrf": csrf_de(prof_web)},
        files={"arquivo": ("mapa.svg", b"<svg onload='alert(1)'/>", "image/svg+xml")},
    )
    assert "Material enviado." in r.text and "<strong>mental</strong>" in r.text
    m = db.query(Material).one()
    assert "Mapa" in aluno_web.get(f"/editais/{eid}/materiais").text
    assert aluno_web.get(f"/materiais/{m.id}/baixar").headers["content-type"] == "application/octet-stream"
    assert _post(aluno_web, f"/materiais/{m.id}/excluir").status_code == 403
    r = _post(prof_web, f"/materiais/{m.id}/editar", {"nome": "Mapa mental", "descricao_md": ""})
    assert "Material atualizado." in r.text and "Mapa mental" in r.text
    r = _post(prof_web, f"/materiais/{m.id}/excluir")
    assert "excluído" in r.text and "Nenhum material enviado ainda." in r.text

    admin, _ = nova_conta("admin")
    admin_web = cliente.__class__(cliente.app)
    entrar(admin_web, admin.login, "senha-admin-123")
    assert "material_max_mb" in admin_web.get("/admin/config").text
    r = _post(admin_web, "/admin/config", {"variacao_simulado_pct": "15", "fsrs_retencao_desejada": "0.9", "fuso_horario": "America/Sao_Paulo", "material_max_mb": "1"})
    assert "Parâmetros salvos." in r.text
    r = prof_web.post(
        f"/editais/{eid}/materiais", data={"nome": "Grande", "csrf": csrf_de(prof_web)}, files={"arquivo": ("g.bin", b"x" * (1024 * 1024 + 1))}
    )
    assert r.status_code == 400 and "limite de 1 MB" in r.text
