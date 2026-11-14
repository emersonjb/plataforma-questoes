from __future__ import annotations

from sqlalchemy import create_engine, inspect

from app.db.models import Base
from app.db.sessao import aplicar_migracoes


def test_migracoes_produzem_o_esquema_dos_modelos(tmp_path):
    url = f"sqlite:///{tmp_path / 'migrado.db'}"
    aplicar_migracoes(url)
    insp = inspect(create_engine(url))
    tabelas = set(insp.get_table_names()) - {"alembic_version"}
    assert tabelas == set(Base.metadata.tables)
    for nome, tabela in Base.metadata.tables.items():
        assert {c["name"] for c in insp.get_columns(nome)} == {c.name for c in tabela.columns}, nome
