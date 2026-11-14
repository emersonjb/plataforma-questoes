from __future__ import annotations

import pytest

from app.db.models import QuestaoAlteracao
from app.services import assets, editais, questoes
from app.services.erros import Invalido, SemPermissao
from tests import fabrica

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_criacao_em_lote_valida_cada_tipo(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    n = c["nos"]["1.1"]
    criadas = fabrica.criar_questoes(
        db, c["professor"], c["edital"], [fabrica.ce(n), fabrica.me(n), fabrica.discursiva(n)]
    )
    assert [q.tipo for q in criadas] == ["certo_errado", "multipla_escolha", "discursiva"]
    assert criadas[0].autor_professor_id == c["professor"].id and criadas[1].autor_professor_id is None
    invalidas = [
        fabrica.ce(n, gabarito="A"),
        fabrica.me(n, gabarito="Z"),
        fabrica.me(n, alternativas=["só uma"]),
        fabrica.discursiva(n, gabarito="C"),
        {**fabrica.ce(n), "origem": None},
        {**fabrica.me(n), "origem_banca": None, "origem_ano": None},
        {**fabrica.ce(n), "nos": []},
        {**fabrica.ce(n), "nos": [999999]},
        {**fabrica.ce(n), "texto_base_id": 4242},
    ]
    for item in invalidas:
        with pytest.raises(Invalido):
            questoes.criar_lote(db, c["professor"], c["edital"].id, [item])
    # tudo ou nada
    with pytest.raises(Invalido) as e:
        questoes.criar_lote(db, c["professor"], c["edital"].id, [fabrica.ce(n), fabrica.ce(n, gabarito="X")])
    assert e.value.mensagem.startswith("Questão 2:")
    db.rollback()
    assert len(questoes.listar(db, c["aluno"], c["edital"].id)[0]) == 3


def test_apenas_professor_vinculado_altera_o_banco(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    outro_prof, _ = nova_conta("professor")
    (q,) = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"])])
    for ator in (c["aluno"], outro_prof):
        with pytest.raises(SemPermissao):
            questoes.criar_lote(db, ator, c["edital"].id, [fabrica.ce(c["nos"]["2"])])
        with pytest.raises(SemPermissao):
            questoes.editar(db, ator, q.id, {"enunciado_md": "x"})
        with pytest.raises(SemPermissao):
            questoes.alterar_gabarito(db, ator, q.id, "E", "motivo")
        with pytest.raises(SemPermissao):
            questoes.anular(db, ator, q.id, "motivo")
    assert questoes.obter(db, outro_prof, q.id).id == q.id  # leitura é livre


def test_log_de_alteracoes(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    nos = c["nos"]
    (q,) = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.me(nos["2"])])
    questoes.editar(db, c["professor"], q.id, {"enunciado_md": "Novo enunciado", "nos": [nos["1.1"], nos["2"]]}, "ajuste")
    questoes.editar(db, c["professor"], q.id, {"enunciado_md": "Novo enunciado"})  # sem mudança: sem log
    db.commit()
    with pytest.raises(Invalido):
        questoes.alterar_gabarito(db, c["professor"], q.id, "C", "  ")
    with pytest.raises(Invalido):
        questoes.editar(db, c["professor"], q.id, {"gabarito": "C"})
    with pytest.raises(Invalido):  # remover a alternativa do gabarito
        questoes.editar(db, c["professor"], q.id, {"alternativas": [{"letra": "A", "texto_md": "um"}, {"letra": "C", "texto_md": "três"}]})
    db.rollback()
    questoes.alterar_gabarito(db, c["professor"], q.id, "C", "Gabarito oficial alterado")
    questoes.anular(db, c["professor"], q.id, "Anulada pela banca")
    questoes.reativar(db, c["professor"], q.id, "Engano")
    db.commit()
    hist = questoes.historico(db, c["aluno"], q.id)
    assert [h["tipo"] for h in hist] == ["conteudo", "classificacao", "gabarito", "anulacao", "reativacao"]
    assert hist[0]["antes"] == {"enunciado_md": "Qual?"} and hist[2]["depois"] == {"gabarito": "C"}
    assert db.query(QuestaoAlteracao).count() == 5


def test_listagem_por_subarvore_e_filtros(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    nos = c["nos"]
    fabrica.criar_questoes(
        db,
        c["professor"],
        c["edital"],
        [fabrica.ce(nos["1.1"]), fabrica.me(nos["1.2"]), fabrica.ce(nos["2"]), fabrica.ce(nos["1"], "Sobre a raiz")],
    )
    eid = c["edital"].id
    assert len(questoes.listar(db, c["aluno"], eid, no_id=nos["1"])[0]) == 3
    assert len(questoes.listar(db, c["aluno"], eid, no_id=nos["1"], tipo="multipla_escolha")[0]) == 1
    assert len(questoes.listar(db, c["aluno"], eid, origem="prova_anterior")[0]) == 1
    assert len(questoes.listar(db, c["aluno"], eid, texto="raiz")[0]) == 1
    pagina, cursor = questoes.listar(db, c["aluno"], eid, limite=3)
    resto, fim = questoes.listar(db, c["aluno"], eid, limite=3, cursor=cursor)
    assert len(pagina) == 3 and len(resto) == 1 and fim is None
    arv = editais.arvore(db, c["edital"])
    assert arv[0]["questoes"] == 1 and arv[0]["questoes_subarvore"] == 3


def test_busca_e_importacao_de_copias(db, nova_conta):
    origem = fabrica.cenario(db, nova_conta)
    destino = fabrica.cenario(db, nova_conta)
    tb = questoes.criar_texto_base(db, origem["professor"], origem["edital"].id, "Texto", "Leia o texto.")
    qs = fabrica.criar_questoes(
        db,
        origem["professor"],
        origem["edital"],
        [
            fabrica.me(origem["nos"]["2"], "Sobre licitação", texto_base_id=tb.id),
            fabrica.me(origem["nos"]["2"], "Sobre contratos", texto_base_id=tb.id),
            fabrica.ce(origem["nos"]["2"], "Anulada"),
        ],
    )
    questoes.anular(db, origem["professor"], qs[2].id, "erro")
    achadas, _ = questoes.buscar(db, destino["professor"], texto="licita", banca="fcc", excluir_edital_id=destino["edital"].id)
    assert [q.id for q in achadas] == [qs[0].id]
    alvo = destino["nos"]["2"]
    with pytest.raises(SemPermissao):
        questoes.importar(db, origem["professor"], destino["edital"].id, [{"questao_id": qs[0].id, "nos": [alvo]}])
    with pytest.raises(Invalido):  # nó de outro edital
        questoes.importar(
            db, destino["professor"], destino["edital"].id, [{"questao_id": qs[0].id, "nos": [origem["nos"]["2"]]}]
        )
    r = questoes.importar(
        db,
        destino["professor"],
        destino["edital"].id,
        [{"questao_id": q.id, "nos": [alvo]} for q in qs] + [{"questao_id": qs[0].id, "nos": [alvo]}],
    )
    db.commit()
    assert len(r["criadas"]) == 2 and [i["motivo"] for i in r["ignoradas"]] == [
        "questão anulada na origem",
        "já importada para este edital",
    ]
    a, b = r["criadas"]
    assert a.edital_id == destino["edital"].id and a.copiada_de_questao_id == qs[0].id
    assert a.texto_base_id == b.texto_base_id != tb.id  # texto-base copiado uma vez e compartilhado
    assert [n.id for n in a.nos] == [alvo]
    # sem sincronização
    questoes.editar(db, origem["professor"], qs[0].id, {"enunciado_md": "Mudou"})
    assert a.enunciado_md == "Sobre licitação"


def test_assets_deduplicados_e_validados(db, nova_conta):
    conta, _ = nova_conta("professor")
    a1 = assets.salvar(db, conta, PNG)
    a2 = assets.salvar(db, conta, PNG)
    assert a1.id == a2.id and a1.mime == "image/png"
    _, caminho = assets.obter(db, conta, a1.id)
    assert caminho.read_bytes() == PNG
    with pytest.raises(Invalido):
        assets.salvar(db, conta, b"<svg onload=alert(1)>")
    with pytest.raises(Invalido):
        assets.salvar(db, conta, b"\x89PNG\r\n\x1a\n" + b"0" * (6 * 1024 * 1024))
    lista = assets.referenciados(db, f"![a](asset:{a1.id}) e ![b](asset:999)", None)
    assert lista == [{"id": a1.id, "mime": "image/png", "tamanho": len(PNG), "sha256": a1.sha256, "url": f"/api/v1/assets/{a1.id}"}]
