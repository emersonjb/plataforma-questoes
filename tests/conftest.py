from __future__ import annotations

import itertools

import pytest
from fastapi.testclient import TestClient

from app import tempo
from app.config import get_settings
from app.db import sessao as db_sessao
from app.db.models import Base


@pytest.fixture(autouse=True)
def ambiente(tmp_path, monkeypatch):
    """Cada teste tem seu diretório de dados e banco próprios."""
    monkeypatch.setenv("CONCURSOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CONCURSOS_SECRET_KEY", "chave-de-teste")
    monkeypatch.delenv("CONCURSOS_ADMIN_LOGIN", raising=False)
    monkeypatch.delenv("CONCURSOS_ADMIN_SENHA", raising=False)
    get_settings.cache_clear()
    engine = db_sessao.criar_engine(get_settings().db_url)
    Base.metadata.create_all(engine)
    db_sessao.configurar_engine(engine)
    yield
    tempo.congelar(None)
    db_sessao.configurar_engine(None)
    get_settings.cache_clear()


@pytest.fixture
def db():
    s = db_sessao.nova_sessao()
    yield s
    s.close()


@pytest.fixture
def cliente():
    from app.main import criar_app

    return TestClient(criar_app())  # sem lifespan: o esquema já foi criado pela fixture


_seq = itertools.count(1)


@pytest.fixture
def nova_conta(db):
    """Cria conta e devolve (conta, token)."""
    from app.services import contas

    def criar(papel: str = "aluno", login: str | None = None, senha: str | None = None):
        login = login or f"{papel}{next(_seq)}"
        if papel == "admin":
            conta = contas.criar_admin(db, login, senha or "senha-admin-123")
            _, token = contas.criar_token(db, conta, "teste")
        else:
            conta, token = contas.cadastrar(db, papel=papel, login=login, nome_exibicao=login.title(), senha=senha)
        db.commit()
        return conta, token

    return criar


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
