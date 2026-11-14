"""Engine, fábrica de sessões e migrações."""
from __future__ import annotations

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


def aplicar_migracoes(url: str | None = None) -> None:
    from alembic import command

    command.upgrade(config_alembic(url), "head")
