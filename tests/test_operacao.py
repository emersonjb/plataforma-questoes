from __future__ import annotations

from datetime import UTC, datetime

from app import cli, tempo
from app.config import get_settings
from app.db import sessao as db_sessao
from app.db.models import CartaoRevisao, Conta, Tentativa
from app.services import assets, sessoes
from tests import fabrica
from tests.test_questoes import PNG


def test_backup_restauracao_e_recalculo(db, nova_conta, tmp_path, capsys):
    from alembic import command

    command.stamp(db_sessao.config_alembic(), "head")  # o banco de teste nasce de create_all, sem versão
    tempo.congelar(datetime(2026, 3, 2, 12, tzinfo=UTC))
    c = fabrica.cenario(db, nova_conta)
    (q,) = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"])])
    caminho_asset = assets.salvar(db, c["professor"], PNG).caminho
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id)
    t = sessoes.responder(db, c["aluno"], s.id, q.id, "E")
    db.commit()
    arquivo = tmp_path / "copia.tar.gz"
    assert cli.main(["backup", str(arquivo)]) == 0 and arquivo.stat().st_size > 0

    # estraga os derivados e apaga dados; depois confere recalcular e restaurar
    db.get(Tentativa, t.id).resultado = "acerto"
    db.query(CartaoRevisao).delete()
    db.commit()
    assert cli.main(["recalcular"]) == 0
    assert "1 tentativa(s)" in capsys.readouterr().out
    db.expire_all()
    assert db.get(Tentativa, t.id).resultado == "erro" and db.query(CartaoRevisao).filter_by(ativo=True).count() == 1

    db.query(CartaoRevisao).delete()
    db.query(Tentativa).delete()
    db.commit()
    db.close()
    cfg = get_settings()
    (cfg.uploads_dir / caminho_asset).unlink()
    db_sessao.configurar_engine(None)  # "servidor parado"
    assert cli.main(["restaurar", str(arquivo)]) == 1  # sem --confirmar não mexe em nada
    assert cli.main(["restaurar", str(arquivo), "--confirmar"]) == 0
    novo = db_sessao.nova_sessao()
    assert novo.query(Tentativa).count() == 1 and novo.query(Conta).count() == 2
    assert (cfg.uploads_dir / caminho_asset).read_bytes() == PNG
    novo.close()
