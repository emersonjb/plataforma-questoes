"""Fichas por seções, edição parcial, trava de redução e histórico (SPEC §6.10)."""
from __future__ import annotations

import pytest

from app import tempo
from app.services import fichas
from app.services import secoes_md as m
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from tests import fabrica
from tests.test_ciclos_correcao import T0

FICHA = """\
## Visão geral
Estuda à noite.

## Pontos fracos e prioridades
- 13.6 Sistemas dedutivos — saiu do zero

## Temas

### 13 Lógica

#### 13.6 Sistemas dedutivos
Resolução: 10/12 na lista 2.

#### 13.7 Lógica de predicados
Confunde quantificadores.

### 6.4 Virtualização de rede
Capítulo 8 pendente.
```
## isto não é título
```

## Questões irmãs
- Q66 → Q301, Q302 (ciclo 4)
"""


def _caminhos(texto: str) -> list[str]:
    return [s["caminho"] for s in m.listar(texto)]


def _falha(texto: str, operacoes) -> Invalido:
    with pytest.raises(Invalido) as e:
        m.aplicar(texto, operacoes)
    return e.value


# --------------------------------------------------------------------------- seções


def test_arvore_de_secoes_com_tamanhos_aninhamento_e_bloco_de_codigo():
    secoes = m.listar(FICHA)
    assert [s["caminho"] for s in secoes] == [
        "Visão geral",
        "Pontos fracos e prioridades",
        "Temas",
        "Temas > 13 Lógica",
        "Temas > 13 Lógica > 13.6 Sistemas dedutivos",
        "Temas > 13 Lógica > 13.7 Lógica de predicados",
        "Temas > 6.4 Virtualização de rede",  # o "## isto não é título" está num bloco de código
        "Questões irmãs",
    ]
    temas = next(s for s in secoes if s["caminho"] == "Temas")
    assert temas["nivel"] == 2 and temas["tamanho_proprio"] == 0
    assert temas["tamanho_total"] == len(FICHA[FICHA.index("## Temas"):FICHA.index("## Questões")].strip("\n"))
    folha = next(s for s in secoes if s["caminho"].endswith("13.6 Sistemas dedutivos"))
    assert folha["tamanho_proprio"] == len("Resolução: 10/12 na lista 2.")


def test_niveis_pulados_e_abertura():
    texto = "Anotação livre do aluno.\n\n# Título\n### Pulou um nível\nx\n## Volta\ny"
    assert _caminhos(texto) == ["(abertura)", "Título", "Título > Pulou um nível", "Título > Volta"]
    assert _caminhos("Só texto, sem títulos.") == ["(abertura)"]
    assert _caminhos("") == [] and _caminhos("## A") == ["A"]  # abertura vazia não aparece
    assert m.ler(texto, ["(abertura)"])[0]["texto"] == "Anotação livre do aluno."


def test_enderecos_completo_por_final_ambiguo_e_inexistente():
    assert m.ler(FICHA, ["13.6 Sistemas dedutivos"])[0]["caminho"] == "Temas > 13 Lógica > 13.6 Sistemas dedutivos"
    assert m.ler(FICHA, ["13 Lógica > 13.6 Sistemas dedutivos", "  Temas > 13 Lógica  "])[1]["texto"].startswith("### 13 Lógica")
    duplicada = "## A\n### Pendências\nx\n## B\n### Pendências\ny"
    with pytest.raises(Invalido) as e:
        m.ler(duplicada, ["Pendências"])
    assert "ambíguo" in e.value.mensagem and "A > Pendências" in e.value.mensagem and "B > Pendências" in e.value.mensagem
    assert m.ler(duplicada, ["B > Pendências"])[0]["texto"] == "### Pendências\ny"
    with pytest.raises(Invalido) as e:
        m.ler(FICHA, ["Temas > 99 Nada"])
    assert e.value.codigo == "secao_invalida" and "Questões irmãs" in e.value.mensagem  # lista as seções


# --------------------------------------------------------------------------- operações


def test_substituir_secao_mantem_o_titulo_e_as_vizinhas():
    novo, afetadas = m.aplicar(FICHA, [{"substituir_secao": "13.6 Sistemas dedutivos", "texto": "Domina resolução (Q1589)."}])
    assert "#### 13.6 Sistemas dedutivos\n\nDomina resolução (Q1589).\n\n#### 13.7" in novo
    assert "10/12" not in novo and novo.count("####") == 2
    assert afetadas == [{"caminho": "Temas > 13 Lógica > 13.6 Sistemas dedutivos",
                         "tamanho": len("#### 13.6 Sistemas dedutivos\n\nDomina resolução (Q1589).")}]
    # mãe: troca a árvore abaixo dela; títulos do texto têm de ser mais profundos
    novo, _ = m.aplicar(FICHA, [{"substituir_secao": "Temas", "texto": "### 1 Redes\nNo zero.", "reducao_intencional": True}])
    assert "#### 13.6" not in novo and "## Temas\n\n### 1 Redes\nNo zero.\n\n## Questões irmãs" in novo
    e = _falha(FICHA, [{"substituir_secao": "13 Lógica", "texto": "## Raso demais"}])
    assert e.codigo == "edicao_invalida" and "mais profundo" in e.mensagem
    e = _falha("Abertura.\n## A\nx", [{"substituir_secao": "(abertura)", "texto": "## Seção nova"}])
    assert "não pode ter títulos" in e.mensagem
    novo, _ = m.aplicar("Abertura.\n## A\nx", [{"substituir_secao": "(abertura)", "texto": "Outra abertura."}])
    assert novo == "Outra abertura.\n\n## A\nx"


def test_nova_secao_dentro_de_depois_de_e_no_fim():
    novo, afetadas = m.aplicar(FICHA, [
        {"nova_secao": "6.5 SDN", "texto": "Começou.", "depois_de": "6.4 Virtualização de rede"},
        {"nova_secao": "13.8 Argumentação", "dentro_de": "13 Lógica", "depois_de": "13.6 Sistemas dedutivos"},
        {"nova_secao": "Padrões de erro", "texto": "- Lê rápido demais."},
    ])
    caminhos = _caminhos(novo)
    assert caminhos.index("Temas > 13 Lógica > 13.8 Argumentação") == caminhos.index("Temas > 13 Lógica > 13.6 Sistemas dedutivos") + 1
    assert caminhos.index("Temas > 6.5 SDN") == caminhos.index("Temas > 6.4 Virtualização de rede") + 1
    assert caminhos[-1] == "Padrões de erro" and novo.rstrip().endswith("## Padrões de erro\n\n- Lê rápido demais.")
    assert "### 6.5 SDN\n\nComeçou." in novo and "#### 13.8 Argumentação\n\n#### 13.7" in novo
    assert [a["caminho"] for a in afetadas] == ["Temas > 6.5 SDN", "Temas > 13 Lógica > 13.8 Argumentação", "Padrões de erro"]
    assert "já existe" in _falha(FICHA, [{"nova_secao": "13.7 Lógica de predicados", "dentro_de": "13 Lógica"}]).mensagem
    assert "já existe" in _falha(FICHA, [{"nova_secao": "Temas"}]).mensagem
    assert "não é subseção direta" in _falha(FICHA, [{"nova_secao": "X", "dentro_de": "Temas", "depois_de": "13.6 Sistemas dedutivos"}]).mensagem
    assert "sem '#'" in _falha(FICHA, [{"nova_secao": "## X"}]).mensagem
    assert "mais profundo" in _falha(FICHA, [{"nova_secao": "X", "dentro_de": "Temas", "texto": "## Y"}]).mensagem


def test_acrescentar_no_texto_proprio_antes_das_subsecoes_e_no_fim():
    novo, afetadas = m.aplicar(FICHA, [
        {"acrescentar": "- 6.4 Virtualização — capítulo 8", "secao": "Pontos fracos e prioridades"},
        {"acrescentar": "Grupo com dois subtemas.", "secao": "13 Lógica"},
        {"acrescentar": "- Q69 → Q310 (ciclo 5)", "secao": "Questões irmãs"},
    ])
    assert "- 13.6 Sistemas dedutivos — saiu do zero\n- 6.4 Virtualização — capítulo 8\n\n## Temas" in novo
    assert "### 13 Lógica\n\nGrupo com dois subtemas.\n\n#### 13.6" in novo  # antes da primeira subseção
    assert novo.endswith("- Q66 → Q301, Q302 (ciclo 4)\n- Q69 → Q310 (ciclo 5)\n")
    assert afetadas[1]["caminho"] == "Temas > 13 Lógica"
    novo, afetadas = m.aplicar("Texto livre.\n", [{"acrescentar": "Mais uma linha."}])
    assert novo == "Texto livre.\nMais uma linha.\n" and afetadas == [{"caminho": "(abertura)", "tamanho": len("Texto livre.\nMais uma linha.")}]


def test_remover_e_trocar_restrito_a_secao():
    novo, afetadas = m.aplicar(FICHA, [{"remover_secao": "13 Lógica"}])
    assert "#### 13.6" not in novo and "#### 13.7" not in novo and "### 6.4" in novo
    assert afetadas == [{"caminho": "Temas > 13 Lógica", "removida": True}]
    texto = "## A\n- pendente\n## B\n- pendente"
    assert "aparece 2 vezes" in _falha(texto, [{"trocar": "- pendente", "por": "- feito"}]).mensagem
    novo, afetadas = m.aplicar(texto, [{"trocar": "- pendente", "por": "- feito", "secao": "B"}])
    assert novo == "## A\n- pendente\n## B\n- feito" and afetadas[0]["caminho"] == "B"
    assert "não foi encontrado" in _falha(texto, [{"trocar": "- feito", "por": "x", "secao": "A"}]).mensagem
    # renomear é trocar a linha do título; a seção afetada já sai com o nome novo
    novo, afetadas = m.aplicar(texto, [{"trocar": "## B", "por": "## B2"}])
    assert afetadas == [{"caminho": "B2", "tamanho": len("## B2\n- pendente")}]


def test_trava_por_secao():
    grande = "## Tema\n" + "\n".join(f"- item {i:04d} com detalhe" for i in range(120)) + "\n## Outro\nx"
    e = _falha(grande, [{"substituir_secao": "Tema", "texto": "- resumo"}])
    assert e.codigo == "reducao_grande" and "Operação 1" in e.mensagem
    novo, _ = m.aplicar(grande, [{"substituir_secao": "Tema", "texto": "- resumo", "reducao_intencional": True}])
    assert "## Tema\n\n- resumo\n\n## Outro" in novo
    pequena = "## Tema\n- um item curto\n- outro item"  # abaixo do piso: sem trava
    assert m.aplicar(pequena, [{"substituir_secao": "Tema", "texto": "- x"}])[0] == "## Tema\n\n- x"
    assert not m.passa_da_trava(10_000, 8_000) and m.passa_da_trava(10_000, 7_999) and not m.passa_da_trava(1_999, 0)


def test_ordem_tudo_ou_nada_e_validacao():
    # a segunda operação vê a seção criada pela primeira
    novo, _ = m.aplicar("", [{"nova_secao": "Temas"}, {"nova_secao": "1.1 Atos", "dentro_de": "Temas", "texto": "x"}])
    assert novo == "## Temas\n\n### 1.1 Atos\n\nx"
    e = _falha(FICHA, [{"acrescentar": "ok", "secao": "Visão geral"}, {"remover_secao": "Inexistente"}])
    assert e.mensagem.startswith("Operação 2 (remover_secao)") and "Nenhuma operação foi gravada" in e.mensagem
    assert "use uma das operações" in _falha(FICHA, [{"apagar": "Temas"}]).mensagem
    assert "use uma das operações" in _falha(FICHA, [{"remover_secao": "Temas", "trocar": "x", "por": "y"}]).mensagem
    assert "aceita" in _falha(FICHA, [{"remover_secao": "Temas", "texto": "x"}]).mensagem
    assert "ao menos uma" in _falha(FICHA, []).mensagem
    assert "No máximo" in _falha(FICHA, [{"acrescentar": "x"}] * (m.MAX_OPERACOES + 1)).mensagem


# --------------------------------------------------------------------------- serviço: trava, histórico, permissões


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    return fabrica.cenario(db, nova_conta)


def test_trava_da_escrita_completa(db, c):
    prof, eid = c["professor"], c["edital"].id
    longo = "## Temas\n" + "x" * 3000
    v = fichas.escrever_edital(db, prof, eid, longo, 0)["versao"]
    with pytest.raises(Invalido) as e:
        fichas.escrever_edital(db, prof, eid, "## Temas\ncurto", v)
    assert e.value.codigo == "reducao_grande" and "3009 → 14" in e.value.mensagem
    assert fichas.escrever_edital(db, prof, eid, longo[:2500], v)["versao"] == v + 1  # até 20% menor passa
    v = fichas.escrever_edital(db, prof, eid, "## Temas\ncurto", v + 1, reducao_intencional=True)["versao"]
    fichas.escrever_geral(db, c["aluno"], c["aluno"].id, "y" * 3000, 0)
    assert fichas.escrever_geral(db, c["aluno"], c["aluno"].id, "", 1, trava=False)["versao"] == 2  # web: sem trava


def test_edicao_parcial_no_servico(db, c):
    prof, eid = c["professor"], c["edital"].id
    r = fichas.editar_edital(db, prof, eid, [{"nova_secao": "Visão geral", "texto": "Começando."}], 0)  # ficha inexistente
    assert r["versao"] == 1 and r["conteudo_md"] == "## Visão geral\n\nComeçando." and r["secoes_afetadas"][0]["caminho"] == "Visão geral"
    with pytest.raises(Conflito):  # conflito antes de qualquer erro de operação
        fichas.editar_edital(db, prof, eid, [{"remover_secao": "Inexistente"}], 0)
    with pytest.raises(Invalido):
        fichas.editar_edital(db, prof, eid, [{"remover_secao": "Inexistente"}], 1)
    assert fichas.ler_edital(db, prof, eid)["versao"] == 1
    with pytest.raises(SemPermissao):  # o aluno só lê a ficha do edital
        fichas.editar_edital(db, c["aluno"], eid, [{"acrescentar": "x"}], 1)
    assert fichas.secoes_edital(db, c["aluno"], eid)["secoes"][0]["caminho"] == "Visão geral"
    assert fichas.ler_secoes_edital(db, c["aluno"], eid, ["Visão geral"])["versao"] == 1
    resumo = fichas.resumo_da_escrita(r)
    assert "conteudo_md" not in resumo and resumo["tamanho"] == len(r["conteudo_md"]) and resumo["secoes_afetadas"]


def test_historico_guarda_cada_versao_e_restaura(db, c, nova_conta):
    aluno, prof, eid = c["aluno"], c["professor"], c["edital"].id
    fichas.escrever_geral(db, aluno, aluno.id, "v1 do aluno", 0)  # versão 0 → 1: nada a guardar
    fichas.editar_geral(db, prof, aluno.id, [{"acrescentar": "nota do professor"}], 1)
    fichas.escrever_geral(db, aluno, aluno.id, "v3", 2, trava=False)
    h = fichas.historico_geral(db, aluno, aluno.id)
    assert h["versao_atual"] == 3 and [x["versao"] for x in h["versoes"]] == [3, 2, 1]
    assert [x["atual"] for x in h["versoes"]] == [True, False, False]
    assert h["versoes"][1]["autor"] == prof.nome_exibicao and h["versoes"][2]["autor"] == aluno.nome_exibicao
    assert h["versoes"][0]["variacao"] == len("v3") - len("v1 do aluno\nnota do professor")
    assert fichas.versao_geral(db, prof, aluno.id, 2)["conteudo_md"] == "v1 do aluno\nnota do professor"
    with pytest.raises(NaoEncontrado):
        fichas.versao_geral(db, aluno, aluno.id, 7)

    # restaurar: versão nova com o texto antigo, sem trava; o histórico não é reescrito
    r = fichas.restaurar_geral(db, aluno, aluno.id, 1, 3)
    assert r["versao"] == 4 and r["conteudo_md"] == "v1 do aluno"
    assert [x["versao"] for x in fichas.historico_geral(db, aluno, aluno.id)["versoes"]] == [4, 3, 2, 1]
    with pytest.raises(Conflito):
        fichas.restaurar_geral(db, aluno, aluno.id, 2, 3)

    # ficha do edital: o aluno lê o histórico, mas não restaura
    fichas.escrever_edital(db, prof, eid, "primeira", 0)
    fichas.escrever_edital(db, prof, eid, "segunda", 1)
    assert [x["versao"] for x in fichas.historico_edital(db, aluno, eid)["versoes"]] == [2, 1]
    with pytest.raises(SemPermissao):
        fichas.restaurar_edital(db, aluno, eid, 1, 2)
    outro_aluno, _ = nova_conta("aluno")
    with pytest.raises(SemPermissao):
        fichas.historico_edital(db, outro_aluno, eid)
    with pytest.raises(SemPermissao):
        fichas.historico_geral(db, outro_aluno, aluno.id)

    # troca de professor: o histórico fica com o edital; o anterior perde o acesso
    novo, _ = nova_conta("professor")
    fabrica.vincular(db, aluno, novo, c["edital"])
    assert fichas.restaurar_edital(db, novo, eid, 1, 2)["conteudo_md"] == "primeira"
    with pytest.raises(SemPermissao):
        fichas.historico_edital(db, prof, eid)


def test_diferenca_por_linha():
    d = fichas.diferenca("a\nb\nc\nd\ne\nf\ng\nh", "a\nb\nC\nd\ne\nf\ng\nh\ni")
    assert ("saiu", "c") in d and ("entrou", "C") in d and ("entrou", "i") in d and ("pulo", "…") in d
    assert fichas.diferenca("igual", "igual") == []
