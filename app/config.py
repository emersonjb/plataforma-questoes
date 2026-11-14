"""Configuração por variáveis de ambiente."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str
    port: int
    secret_key: str
    admin_login: str | None
    admin_senha: str | None
    max_upload_bytes: int = 5 * 1024 * 1024

    @property
    def db_path(self) -> Path:
        return self.data_dir / "concursos.db"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


def _secret_key(data_dir: Path) -> str:
    """Usa CONCURSOS_SECRET_KEY ou gera e persiste uma chave no diretório de dados."""
    env = os.environ.get("CONCURSOS_SECRET_KEY")
    if env:
        return env
    arquivo = data_dir / "secret_key"
    if arquivo.exists():
        return arquivo.read_text().strip()
    chave = secrets.token_urlsafe(48)
    arquivo.write_text(chave)
    arquivo.chmod(0o600)
    return chave


@lru_cache
def get_settings() -> Settings:
    data_dir = Path(os.environ.get("CONCURSOS_DATA_DIR", "./dados")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "uploads").mkdir(exist_ok=True)
    return Settings(
        data_dir=data_dir,
        host=os.environ.get("CONCURSOS_HOST", "0.0.0.0"),
        port=int(os.environ.get("CONCURSOS_PORT", "8000")),
        secret_key=_secret_key(data_dir),
        admin_login=os.environ.get("CONCURSOS_ADMIN_LOGIN") or None,
        admin_senha=os.environ.get("CONCURSOS_ADMIN_SENHA") or None,
    )
