"""Engine, fábrica de sessões e migrações."""
from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_engine: Engine | None = None
_fabrica: sessionmaker[Session] | None = None


def criar_engine(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


def get_engine() -> Engine:
    global _engine, _fabrica
    if _engine is None:
        _engine = criar_engine(get_settings().db_url)
        _fabrica = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def configurar_engine(engine: Engine | None) -> None:
    """Troca o engine (testes, restauração de backup)."""
    global _engine, _fabrica
    if _engine is not None and _engine is not engine:
        _engine.dispose()
    _engine = engine
    _fabrica = sessionmaker(engine, expire_on_commit=False) if engine is not None else None


def nova_sessao() -> Session:
    get_engine()
    assert _fabrica is not None
    return _fabrica()


@contextmanager
def transacao() -> Iterator[Session]:
    """Sessão com commit ao final e rollback em erro."""
    db = nova_sessao()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def config_alembic(url: str | None = None):
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url or get_settings().db_url)
    return cfg


def _caminho_do_banco(url: str) -> Path | None:
    from sqlalchemy.engine import make_url

    u = make_url(url)
    if u.get_backend_name() != "sqlite" or not u.database or u.database == ":memory:":
        return None
    return Path(u.database).resolve()


def _revisoes(cfg, caminho: Path) -> tuple[str | None, str | None, bool]:
    """(revisão atual, revisão-alvo, banco tem tabelas). Só lê o banco."""
    import sqlite3

    from alembic.script import ScriptDirectory

    alvo = ScriptDirectory.from_config(cfg).get_current_head()
    conn = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    try:
        tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        atual = None
        if "alembic_version" in tabelas:
            linha = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            atual = linha[0] if linha else None
    finally:
        conn.close()
    return atual, alvo, bool(tabelas - {"alembic_version", "sqlite_sequence"})


def copiar_antes_de_migrar(url: str | None = None) -> Path | None:
    """Cópia do banco antes de aplicar migração pendente (SPEC §11).

    Banco novo (sem tabelas) ou já atualizado: nada a fazer. A cópia usa a API de backup do
    SQLite (consistente mesmo com o servidor no ar) e passa por `quick_check`; se qualquer passo
    falhar, a exceção sobe e a migração não é aplicada.
    """
    import sqlite3
    from datetime import datetime

    url = url or get_settings().db_url
    caminho = _caminho_do_banco(url)
    if caminho is None or not caminho.is_file():
        return None
    cfg = config_alembic(url)
    atual, alvo, tem_tabelas = _revisoes(cfg, caminho)
    if not tem_tabelas or atual == alvo:
        return None
    pasta = caminho.parent / "backups"
    pasta.mkdir(exist_ok=True)
    base = f"antes-de-{alvo}-{datetime.now():%Y%m%d-%H%M%S}"
    destino = pasta / f"{base}.db"
    n = 1
    while destino.exists():
        destino = pasta / f"{base}-{n}.db"
        n += 1
    origem = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    copia = sqlite3.connect(destino)
    try:
        with copia:
            origem.backup(copia)
        verificacao = copia.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        origem.close()
        copia.close()
    if verificacao != "ok":
        raise RuntimeError(f"A cópia de segurança {destino} não passou na verificação ({verificacao}); migração cancelada")
    print(f"Cópia de segurança do banco antes da migração {atual} → {alvo}: {destino}", file=sys.stderr, flush=True)
    return destino


def aplicar_migracoes(url: str | None = None) -> Path | None:
    """Aplica as migrações pendentes, copiando o banco antes. Devolve o caminho da cópia, se houve."""
    from alembic import command

    copia = copiar_antes_de_migrar(url)
    command.upgrade(config_alembic(url), "head")
    return copia
