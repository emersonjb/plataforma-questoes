from __future__ import annotations

import re

from app.db.models import Edital, Questao
from app.services import contas
from app.web.editais import arvore_de_texto
from tests import fabrica
from tests.test_questoes import PNG
from tests.test_web_contas import csrf_de, entrar


def _com_senha(db, conta, senha="senha-de-teste-1"):
    contas.definir_senha(db, conta, senha)
    db.commit()
    return senha


def _post(cliente, url, dados=None, **kw):
    return cliente.post(url, data={**(dados or {}), "csrf": csrf_de(cliente)}, **kw)


def test_arvore_de_texto():
    arv = arvore_de_texto("1 Constitucional\n  1.1 Direitos\n    Remédios\n  1.2. Estado\n\n- Português\n")
    assert [(n["codigo"], n["titulo"]) for n in arv] == [("1", "Constitucional"), (None, "Português")]
    assert [(n["codigo"], n["titulo"]) for n in arv[0]["filhos"]] == [("1.1", "Direitos"), ("1.2", "Estado")]
    assert arv[0]["filhos"][0]["filhos"][0]["titulo"] == "Remédios"


def test_aluno_cria_configura_e_pede_ajuda_pela_web(cliente, db, nova_conta):
    aluno, _ = nova_conta("aluno", senha="senha-de-teste-1")
    prof, _ = nova_conta("professor", senha="senha-de-teste-1")
    entrar(cliente, aluno.login, "senha-de-teste-1")
    r = _post(
        cliente,
        "/editais/novo",
        {"titulo": "Técnico", "banca": "FGV", "ano": "2026", "ciclo_intervalo_dias": "5", "temas": "1 Português\n  1.1 Crase\n2 Lógica"},
    )
    assert r.status_code == 200 and "Edital criado." in r.text and "Crase" in r.text
    edital = db.query(Edital).one()
    assert edital.ciclo_intervalo_dias == 5

    r = _post(
        cliente,
        f"/editais/{edital.id}/config",
        {
            "titulo": "Técnico Judiciário", "ano": "2026", "ciclo_intervalo_dias": "10", "pct_revisao_em_sessao": "20",
            "limiar_acerto_discursiva": "70", "duracao_min": "180", "total_questoes": "60", "pont_acerto": "1",
            "pont_erro": "-0,5", "pont_branco": "0", "nota_corte": "", "tipos": "certo_errado", "permitir_branco": "on",
        },
    )  # fmt: skip
    assert "Configuração salva." in r.text
    db.expire_all()
    assert edital.titulo == "Técnico Judiciário" and edital.regras_simulado["pontuacao"]["erro"] == -0.5
    assert edital.regras_simulado["anulada_pontua"] is False and edital.pct_revisao_em_sessao == 20
    r = _post(cliente, f"/editais/{edital.id}/config", {"titulo": "X", "ciclo_intervalo_dias": "abc"})
    assert r.status_code == 400 and "número inteiro" in r.text

    r = _post(cliente, f"/editais/{edital.id}/pedido", {"professor_login": prof.login})
    assert "Pedido de ajuda enviado." in r.text and "Pedido pendente" in r.text

    outro = cliente.__class__(cliente.app)
    entrar(outro, prof.login, "senha-de-teste-1")
    r = outro.get("/pedidos")
    assert aluno.nome_exibicao in r.text
    pid = re.search(r"/pedidos/(\d+)/responder", r.text).group(1)
    r = _post(outro, f"/pedidos/{pid}/responder", {"acao": "aceitar"})
    assert "Pedido aceito" in r.text
    assert "Técnico Judiciário" in outro.get("/editais").text


def test_professor_gerencia_questoes_pela_web(cliente, db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    senha = _com_senha(db, c["professor"])
    entrar(cliente, c["professor"].login, senha)
    eid, no = c["edital"].id, c["nos"]["1.1"]

    r = cliente.post("/assets/enviar", files={"arquivo": ("f.png", PNG, "image/png")}, headers={"X-CSRF-Token": csrf_de(cliente)})
    asset_id = re.search(r"asset:(\d+)", r.text).group(1)
    assert cliente.get(f"/assets/{asset_id}").content == PNG

    r = cliente.post("/previa", data={"campo": "enunciado_md", "enunciado_md": r"Seja \(x\) e R$ 5"}, headers={"X-CSRF-Token": csrf_de(cliente)})
    assert '<span class="math inline">x</span>' in r.text and "R$ 5" in r.text

    assert cliente.get(f"/editais/{eid}/questoes/nova?tipo=multipla_escolha").status_code == 200
    r = _post(
        cliente,
        f"/editais/{eid}/questoes/nova",
        {"tipo": "multipla_escolha", "enunciado_md": f"Veja ![fig](asset:{asset_id})", "alt_A": "um", "alt_B": "dois",
         "alt_C": "três", "gabarito": "D", "origem": "professor", "nos": str(no)},
    )  # fmt: skip
    assert r.status_code == 400 and "gabarito deve ser a letra" in r.text and "três" in r.text
    r = _post(
        cliente,
        f"/editais/{eid}/questoes/nova",
        {"tipo": "multipla_escolha", "enunciado_md": f"Veja ![fig](asset:{asset_id})", "alt_A": "um", "alt_B": "dois",
         "gabarito": "B", "origem": "prova_anterior", "origem_banca": "FCC", "origem_ano": "2023", "nos": str(no)},
    )  # fmt: skip
    assert "Questão criada." in r.text and f'src="/assets/{asset_id}"' in r.text and "FCC · 2023" in r.text
    q = db.query(Questao).one()

    r = _post(cliente, f"/questoes/{q.id}/editar", {"enunciado_md": "Novo texto", "alt_A": "um", "alt_B": "dois", "origem": "professor", "nos": str(no)})
    assert "Questão atualizada." in r.text and "Novo texto" in r.text
    r = _post(cliente, f"/questoes/{q.id}/gabarito", {"gabarito": "A", "motivo_md": "Erro de digitação"})
    assert "Gabarito alterado" in r.text and "B → A" in r.text
    r = _post(cliente, f"/questoes/{q.id}/anulacao", {"acao": "anular", "motivo_md": "Ambígua"})
    assert "Questão anulada" in r.text

    r = _post(cliente, f"/editais/{eid}/textos-base", {"titulo": "Texto I", "conteudo_md": "Leia."})
    assert "Texto-base criado." in r.text and "Texto I" in r.text
    assert "#%d" % q.id in cliente.get(f"/editais/{eid}/questoes?no_id={c['nos']['1']}").text

    # importação a partir de outro edital
    outro = fabrica.cenario(db, nova_conta)
    (fonte,) = fabrica.criar_questoes(db, outro["professor"], outro["edital"], [fabrica.me(outro["nos"]["2"], "Sobre licitação")])
    r = cliente.get(f"/editais/{eid}/importar?texto=licita")
    assert f'value="{fonte.id}"' in r.text
    r = _post(cliente, f"/editais/{eid}/importar", {"questao_id": str(fonte.id), "no_id": str(c["nos"]["2"])})
    assert "1 questão(ões) importada(s)." in r.text


def test_aluno_ve_questoes_sem_gabarito_e_nao_edita(cliente, db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    (q,) = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"], "Assertiva secreta")])
    senha = _com_senha(db, c["aluno"])
    entrar(cliente, c["aluno"].login, senha)
    r = cliente.get(f"/questoes/{q.id}")
    assert "Assertiva secreta" in r.text and "Gabarito" not in r.text
    assert cliente.get(f"/questoes/{q.id}/editar").status_code == 403
    assert cliente.get(f"/editais/{c['edital'].id}/questoes/nova").status_code == 403
    assert _post(cliente, f"/questoes/{q.id}/anulacao", {"acao": "anular", "motivo_md": "x"}).status_code == 403
    # árvore: dono edita tema
    no = c["nos"]["1.2"]
    assert cliente.get(f"/editais/{c['edital'].id}/nos/{no}").status_code == 200
    r = _post(cliente, f"/editais/{c['edital'].id}/nos/{no}", {"titulo": "Renomeado", "pai_id": str(c["nos"]["2"]), "qtd_questoes_prova": "3,5"})
    assert "Tema atualizado." in r.text and "Renomeado" in r.text
    r = _post(cliente, f"/editais/{c['edital'].id}/nos/{c['nos']['2']}/excluir", {})
    assert "classificadas nos temas a excluir" in r.text
    r = _post(cliente, f"/editais/{c['edital'].id}/nos/{c['nos']['2']}/excluir", {"confirmar": "on"})
    assert "2 tema(s) excluído(s)." in r.text
