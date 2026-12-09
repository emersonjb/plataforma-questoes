from __future__ import annotations

import sqlite3

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.db import sessao as db_sessao
from app.db.models import Base, Sessao, SessaoQuestao
from app.db.sessao import aplicar_migracoes, config_alembic
from app.services import chat, contas, fichas, resumos, sessoes
from tests import fabrica

TABELAS_CHAT = {"conversa", "mensagem", "material", "leitura_chat"}
TABELAS_LISTAS = {"lista_fixacao", "lista_fixacao_questao", "execucao_lista"}
TABELAS_FICHAS = {"ficha_versao"}
# 0005: colunas novas (ADD COLUMN) em tabelas existentes, com o valor que as linhas antigas recebem
COLUNAS_TEMPO = {"edital": (0, None), "sessao_questao": (None,)}
ULTIMA = "0005"


def test_migracoes_produzem_o_esquema_dos_modelos(tmp_path):
    url = f"sqlite:///{tmp_path / 'migrado.db'}"
    aplicar_migracoes(url)
    insp = inspect(create_engine(url))
    tabelas = set(insp.get_table_names()) - {"alembic_version"}
    assert tabelas == set(Base.metadata.tables)
    for nome, tabela in Base.metadata.tables.items():
        assert {c["name"] for c in insp.get_columns(nome)} == {c.name for c in tabela.columns}, nome
    indice = next(i for i in insp.get_indexes("conversa") if i["name"] == "uq_conversa_aberta_por_edital")
    assert indice["unique"]
    indice = next(i for i in insp.get_indexes("execucao_lista") if i["name"] == "uq_execucao_lista_pendente")
    assert indice["unique"]


# --------------------------------------------------------------------------- revisão antiga → última, com dados


def _banco_com_dados(tmp_path, revisao: str) -> str:
    """Banco na `revisao` com contas, edital, questões, estudo, resumo e fichas (e chat, a partir da 0002).

    Os dados entram pelos serviços que só usam tabelas daquela revisão; a sessão de estudo é montada
    à mão porque a seleção de questões já consulta tabelas de revisões posteriores. Como os modelos
    já têm as colunas da última revisão, os dados são gravados nela e o banco volta (downgrade) à
    `revisao` pedida, o que remove só o que as migrações posteriores criaram.
    """
    pasta = tmp_path / "instancia"  # fora do banco que a fixture `ambiente` cria em tmp_path
    pasta.mkdir()
    url = f"sqlite:///{pasta / 'concursos.db'}"
    command.upgrade(config_alembic(url), "head")
    engine = db_sessao.criar_engine(url)
    with Session(engine) as db:
        aluno, _ = contas.cadastrar(db, papel="aluno", login="aluna", nome_exibicao="Aluna", senha="senha-da-aluna")
        professor, _ = contas.cadastrar(db, papel="professor", login="prof", nome_exibicao="Prof")
        edital = fabrica.novo_edital(db, aluno)
        fabrica.vincular(db, aluno, professor, edital)
        nos = fabrica.nos_por_codigo(db, edital)
        q1, _ = fabrica.criar_questoes(db, professor, edital, [fabrica.ce(nos["2"]), fabrica.me(nos["1.1"])])
        s = Sessao(aluno_id=aluno.id, edital_id=edital.id, tipo="aberta", parametros={"nos": None, "quantidade": 1})
        s.itens.append(SessaoQuestao(questao_id=q1.id, ordem=1, motivo_selecao="nao_respondida"))
        db.add(s)
        db.flush()
        sessoes.responder(db, aluno, s.id, q1.id, "E", duvidosa=True, comentario="Não lembro do prazo; R$ 1.000,00?")
        if revisao >= "0002":
            m, _ = chat.registrar(db, aluno, edital.id, "Dúvida no chat", "a1", "agente")
            chat.registrar(db, professor, edital.id, "Resposta no chat", "p1", "agente", m.numero)
        resumos.enviar(db, aluno, edital.id, nos["2"], "Atos", "Resumo com \\(x^2\\) e acentuação: ção.")
        fichas.escrever_geral(db, aluno, aluno.id, "Estudo à noite.", 0)
        fichas.escrever_edital(db, professor, edital.id, "Bom em Administrativo.", 0)
        db.commit()
    engine.dispose()
    command.downgrade(config_alembic(url), revisao)
    return url


def _arquivo(url: str) -> str:
    return url.removeprefix("sqlite:///")


def _retrato(caminho: str, tabelas: set[str] | None = None) -> dict[str, object]:
    """Esquema (SQL de criação) e todas as linhas, tabela por tabela."""
    conn = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        nomes = tabelas or {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
        } - {"alembic_version"}
        retrato: dict[str, object] = {}
        for nome in sorted(nomes):
            esquema = conn.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE tbl_name = ? ORDER BY type, name", (nome,)
            ).fetchall()
            linhas = conn.execute(f'SELECT * FROM "{nome}" ORDER BY rowid').fetchall()
            retrato[nome] = (esquema, linhas)
        return retrato
    finally:
        conn.close()


def _revisao(caminho: str) -> str:
    conn = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("revisao", "tabelas_novas", "com_dados"),
    [
        ("0001", TABELAS_CHAT | TABELAS_LISTAS | TABELAS_FICHAS, ("conta", "edital", "questao", "tentativa", "resumo_aluno", "ficha_geral")),
        ("0002", TABELAS_LISTAS | TABELAS_FICHAS, ("conta", "edital", "questao", "tentativa", "resumo_aluno", "ficha_geral", "conversa", "mensagem")),
        ("0003", TABELAS_FICHAS, ("conta", "edital", "questao", "tentativa", "resumo_aluno", "ficha_geral", "ficha_edital", "conversa", "mensagem")),
        ("0004", set(), ("conta", "edital", "questao", "tentativa", "sessao_questao", "resumo_aluno", "ficha_geral", "ficha_edital", "conversa", "mensagem")),
    ],
)
def test_migracao_preserva_os_dados_existentes(tmp_path, revisao, tabelas_novas, com_dados):
    url = _banco_com_dados(tmp_path, revisao)
    caminho = _arquivo(url)
    antes = _retrato(caminho)
    assert set(antes) & tabelas_novas == set()
    assert all(len(antes[t][1]) > 0 for t in com_dados)

    copia = aplicar_migracoes(url)

    # cópia de segurança fiel ao banco de antes da migração
    assert copia is not None and copia.parent == tmp_path / "instancia" / "backups" and copia.name.startswith(f"antes-de-{ULTIMA}-")
    assert _revisao(str(copia)) == revisao and _retrato(str(copia)) == antes

    # tabelas antigas idênticas (esquema e linhas); tabelas novas criadas e vazias
    assert _revisao(caminho) == ULTIMA
    depois = _retrato(caminho)
    assert {t: depois[t] for t in antes if t not in COLUNAS_TEMPO} == {t: v for t, v in antes.items() if t not in COLUNAS_TEMPO}
    # tabelas com colunas novas (0005): mesmas linhas, com as colunas acrescentadas ao fim e o valor padrão
    for tabela, padrao in COLUNAS_TEMPO.items():
        esquema_antes, linhas_antes = antes[tabela]
        esquema_depois, linhas_depois = depois[tabela]
        assert [r[:2] for r in esquema_depois] == [r[:2] for r in esquema_antes]  # mesmos índices, nada recriado
        assert [r[: len(r) - len(padrao)] for r in linhas_depois] == linhas_antes
        assert all(r[len(r) - len(padrao) :] == padrao for r in linhas_depois)
    assert set(depois) - set(antes) == tabelas_novas
    assert all(depois[t][1] == [] for t in tabelas_novas)
    conn = sqlite3.connect(caminho)
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()

    # o app volta a abrir o banco e lê os dados antigos
    engine = db_sessao.criar_engine(url)
    with Session(engine) as db:
        assert contas.autenticar_senha(db, "aluna", "senha-da-aluna").nome_exibicao == "Aluna"
    engine.dispose()

    # a volta (downgrade) remove só as tabelas novas
    command.downgrade(config_alembic(url), revisao)
    assert _revisao(caminho) == revisao and _retrato(caminho) == antes


def test_sem_copia_em_banco_novo_ou_ja_atualizado(tmp_path):
    url = f"sqlite:///{tmp_path / 'novo.db'}"
    assert aplicar_migracoes(url) is None  # banco novo
    assert aplicar_migracoes(url) is None  # já na última revisão
    assert not (tmp_path / "backups").exists()


def test_falha_na_copia_impede_a_migracao(tmp_path):
    url = _banco_com_dados(tmp_path, "0002")
    antes = _retrato(_arquivo(url))
    (tmp_path / "instancia" / "backups").write_text("não é uma pasta")  # a cópia não tem onde ser gravada
    with pytest.raises(OSError):
        aplicar_migracoes(url)
    assert _revisao(_arquivo(url)) == "0002" and _retrato(_arquivo(url)) == antes
