from __future__ import annotations

import pytest

from app.db.models import Questao
from app.services import editais, pedidos, questoes
from app.services.erros import Conflito, Invalido, SemPermissao
from tests import fabrica


def _titulos(arvore):
    return [(n["titulo"], _titulos(n["filhos"])) for n in arvore]


def test_criar_edital_com_arvore_e_padroes(db, nova_conta):
    aluno, _ = nova_conta("aluno")
    edital = fabrica.novo_edital(db, aluno)
    arv = editais.arvore(db, edital)
    assert [n["codigo"] for n in arv] == ["1", "2", "3"]
    assert [f["codigo"] for f in arv[0]["filhos"]] == ["1.1", "1.2"]
    d = editais.edital_dict(edital, detalhado=True)
    assert d["pct_revisao_em_sessao"] == 30 and d["limiar_acerto_discursiva"] == 60
    assert d["regras_simulado"]["anulada_pontua"] is True and d["regras_simulado"]["total_questoes"] == 120


def test_regras_de_simulado_validadas(db, nova_conta):
    aluno, _ = nova_conta("aluno")
    with pytest.raises(Invalido):
        fabrica.novo_edital(db, aluno, regras_simulado={"total_questoes": 0})
    with pytest.raises(Invalido):
        fabrica.novo_edital(db, aluno, regras_simulado={"tipos": ["oral"]})
    with pytest.raises(Invalido):
        fabrica.novo_edital(db, aluno, regras_simulado={"inventada": 1})
    e = fabrica.novo_edital(db, aluno, regras_simulado={"pontuacao": {"erro": -1}, "tipos": ["certo_errado"]})
    assert editais.normalizar_regras_simulado(e.regras_simulado)["pontuacao"] == {"acerto": 1, "erro": -1, "branco": 0}


def test_somente_dono_configura_e_professor_vinculado_edita_arvore(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    outro_aluno, _ = nova_conta("aluno")
    outro_prof, _ = nova_conta("professor")
    eid = c["edital"].id
    with pytest.raises(SemPermissao):
        editais.atualizar(db, outro_aluno, eid, {"titulo": "X"})
    with pytest.raises(SemPermissao):
        editais.atualizar(db, c["professor"], eid, {"titulo": "X"})
    with pytest.raises(SemPermissao):
        editais.criar_no(db, outro_prof, eid, {"titulo": "Novo"})
    with pytest.raises(SemPermissao):
        editais.criar_no(db, outro_aluno, eid, {"titulo": "Novo"})
    assert editais.criar_no(db, c["professor"], eid, {"titulo": "Do professor"}).ordem == 3
    assert editais.criar_no(db, c["aluno"], eid, {"titulo": "Do aluno", "pai_id": c["nos"]["2"]}).ordem == 0
    assert editais.atualizar(db, c["aluno"], eid, {"ciclo_intervalo_dias": 14, "arquivado": True}).arquivado
    # qualquer aluno ou professor lê; o admin não
    assert editais.obter(db, outro_aluno, eid).id == eid
    admin, _ = nova_conta("admin")
    with pytest.raises(SemPermissao):
        editais.obter(db, admin, eid)


def test_mover_no_nao_cria_ciclo(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    with pytest.raises(Invalido):
        editais.atualizar_no(db, c["aluno"], c["edital"].id, c["nos"]["1"], {"pai_id": c["nos"]["1.1"]})
    editais.atualizar_no(db, c["aluno"], c["edital"].id, c["nos"]["1.2"], {"pai_id": c["nos"]["2"], "titulo": "Movido"})
    arv = editais.arvore(db, c["edital"])
    assert _titulos(arv)[1] == ("Direito Administrativo", [("Movido", [])])


def test_excluir_no_com_questoes_exige_decisao(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    nos, eid = c["nos"], c["edital"].id
    q1, q2 = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(nos["1.1"]), fabrica.ce(nos["1.2"])])
    with pytest.raises(Conflito) as e:
        editais.excluir_no(db, c["aluno"], eid, nos["1"])
    assert e.value.codigo == "no_com_questoes"
    r = editais.excluir_no(db, c["aluno"], eid, nos["1.1"], reclassificar_para=nos["2"])
    assert r == {"nos_removidos": 1, "questoes_afetadas": 1}
    assert [n.id for n in db.get(Questao, q1.id).nos] == [nos["2"]]
    r = editais.excluir_no(db, c["aluno"], eid, nos["1"], confirmar_remocao_classificacao=True)
    assert r["nos_removidos"] == 2 and db.get(Questao, q2.id).nos == []
    assert [n["codigo"] for n in editais.arvore(db, c["edital"])] == ["2", "3"]


def test_substituir_arvore_preserva_ids_cria_e_remove(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    nos, eid = c["nos"], c["edital"].id
    nova = [
        {"id": nos["2"], "titulo": "Administrativo", "filhos": [{"id": nos["1.1"]}, {"titulo": "Atos"}]},
        {"id": nos["1"], "filhos": []},
    ]
    arv = editais.substituir_arvore(db, c["professor"], eid, nova, confirmar_remocao_classificacao=True)
    assert _titulos(arv) == [
        ("Administrativo", [("Direitos fundamentais", []), ("Atos", [])]),
        ("Direito Constitucional", []),
    ]
    assert arv[0]["id"] == nos["2"] and arv[0]["filhos"][0]["id"] == nos["1.1"]


def test_copia_de_edital_e_independente(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    nos = c["nos"]
    tb = questoes.criar_texto_base(db, c["professor"], c["edital"].id, "Texto I", "Era uma vez ![fig](asset:1)")
    originais = fabrica.criar_questoes(
        db,
        c["professor"],
        c["edital"],
        [fabrica.ce(nos["1.1"], texto_base_id=tb.id), fabrica.me(nos["2"]), fabrica.discursiva(nos["1.2"])],
    )
    questoes.anular(db, c["professor"], originais[1].id, "Duas respostas corretas")
    outro, _ = nova_conta("aluno")
    copia = editais.copiar(db, outro, c["edital"].id, ciclo_intervalo_dias=10)
    db.commit()

    assert copia.aluno_id == outro.id and copia.professor_id is None and copia.copiado_de_edital_id == c["edital"].id
    assert copia.ciclo_intervalo_dias == 10
    assert _titulos(editais.arvore(db, copia)) == _titulos(editais.arvore(db, c["edital"]))
    copiadas, _ = questoes.listar(db, outro, copia.id)
    assert [q.copiada_de_questao_id for q in copiadas] == [q.id for q in originais]
    assert copiadas[1].anulada and copiadas[0].texto_base.edital_id == copia.id
    nos_copia = {n.id for n in editais.nos_do_edital(db, copia.id)}
    assert all({n.id for n in q.nos} <= nos_copia and q.nos for q in copiadas)

    # mudanças posteriores não se propagam em nenhum sentido
    questoes.alterar_gabarito(db, c["professor"], originais[0].id, "E", "Erro material")
    editais.excluir_no(db, c["aluno"], c["edital"].id, nos["2"], confirmar_remocao_classificacao=True)
    db.expire_all()
    assert db.get(Questao, copiadas[0].id).gabarito == "C"
    assert len(editais.nos_do_edital(db, copia.id)) == 5
    with pytest.raises(SemPermissao):  # o professor do original não tem vínculo com a cópia
        questoes.editar(db, c["professor"], copiadas[0].id, {"enunciado_md": "x"})


def test_pedido_de_ajuda_troca_de_professor(db, nova_conta):
    c = fabrica.cenario(db, nova_conta)
    novo_prof, _ = nova_conta("professor")
    eid = c["edital"].id
    with pytest.raises(Conflito):
        pedidos.criar(db, c["aluno"], eid, professor_id=c["professor"].id)
    pedido = pedidos.criar(db, c["aluno"], eid, professor_login=novo_prof.login, mensagem="Pode me ajudar?")
    with pytest.raises(SemPermissao):
        pedidos.aceitar(db, c["professor"], pedido.id)
    pedidos.aceitar(db, novo_prof, pedido.id)
    assert c["edital"].professor_id == novo_prof.id
    with pytest.raises(SemPermissao):  # o anterior perde acesso imediatamente
        questoes.criar_lote(db, c["professor"], eid, [fabrica.ce(c["nos"]["2"])])
    with pytest.raises(Conflito):
        pedidos.recusar(db, novo_prof, pedido.id)
    assert [p.status for p in pedidos.listar(db, c["aluno"])] == ["aceito", "aceito"]
