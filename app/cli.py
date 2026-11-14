"""CLI de operação: python -m app.cli <comando>."""
from __future__ import annotations

import argparse
import getpass
import sys

from app.db.sessao import aplicar_migracoes, transacao
from app.services import contas
from app.services.erros import ErroDominio


def _criar_admin(args: argparse.Namespace) -> int:
    aplicar_migracoes()
    senha = args.senha or getpass.getpass("Senha do administrador: ")
    with transacao() as db:
        conta = contas.criar_admin(db, args.login, senha, args.nome)
        print(f"Administrador criado: {conta.login}")
    return 0


def _backup(args: argparse.Namespace) -> int:
    """Cópia consistente do SQLite (API de backup, funciona com o servidor no ar) + tar dos uploads."""
    import sqlite3
    import tarfile
    import tempfile
    from datetime import datetime
    from pathlib import Path

    from app.config import get_settings

    cfg = get_settings()
    if not cfg.db_path.exists():
        print("Erro: banco de dados não encontrado", file=sys.stderr)
        return 1
    destino = Path(args.destino or f"concursos-backup-{datetime.now():%Y%m%d-%H%M%S}.tar.gz").resolve()
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / "concursos.db"
        origem, alvo = sqlite3.connect(cfg.db_path), sqlite3.connect(copia)
        with alvo:
            origem.backup(alvo)
        origem.close()
        alvo.close()
        with tarfile.open(destino, "w:gz") as tar:
            tar.add(copia, arcname="concursos.db")
            tar.add(cfg.uploads_dir, arcname="uploads")
    print(f"Backup gravado em {destino}")
    return 0


def _restaurar(args: argparse.Namespace) -> int:
    """Substitui banco e uploads pelo conteúdo do backup. O servidor deve estar parado."""
    import shutil
    import tarfile
    import tempfile
    from pathlib import Path

    from app.config import get_settings

    cfg = get_settings()
    arquivo = Path(args.arquivo)
    if not arquivo.is_file():
        print(f"Erro: arquivo não encontrado: {arquivo}", file=sys.stderr)
        return 1
    if not args.confirmar:
        print(
            f"Isto substitui o banco e os uploads em {cfg.data_dir}. Pare o servidor e repita com --confirmar.",
            file=sys.stderr,
        )
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(arquivo, "r:gz") as tar:
            tar.extractall(tmp, filter="data")
        novo_db = Path(tmp) / "concursos.db"
        if not novo_db.is_file():
            print("Erro: o arquivo não é um backup da plataforma (falta concursos.db)", file=sys.stderr)
            return 1
        for sufixo in ("", "-wal", "-shm"):
            Path(str(cfg.db_path) + sufixo).unlink(missing_ok=True)
        shutil.copy2(novo_db, cfg.db_path)
        shutil.rmtree(cfg.uploads_dir, ignore_errors=True)
        novos_uploads = Path(tmp) / "uploads"
        if novos_uploads.is_dir():
            shutil.copytree(novos_uploads, cfg.uploads_dir)
        else:
            cfg.uploads_dir.mkdir(parents=True, exist_ok=True)
    aplicar_migracoes()  # um backup antigo pode estar numa versão anterior do esquema
    print(f"Backup restaurado em {cfg.data_dir}")
    return 0


def _recalcular(args: argparse.Namespace) -> int:
    from app.services import recalculo

    aplicar_migracoes()
    with transacao() as db:
        total = recalculo.recalcular_tudo(db)
    print(
        f"Recalculado: {total['tentativas']} tentativa(s), {total['simulados']} simulado(s), {total['cartoes']} cartão(ões) de revisão."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Operação da plataforma Concursos")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("criar-admin", help="Cria uma conta de administrador")
    p.add_argument("login")
    p.add_argument("--nome", default=None, help="Nome de exibição")
    p.add_argument("--senha", default=None, help="Senha (se omitida, é pedida no terminal)")
    p.set_defaults(func=_criar_admin)

    p = sub.add_parser("backup", help="Gera um .tar.gz com o banco (cópia consistente) e os uploads")
    p.add_argument("destino", nargs="?", default=None, help="Arquivo de saída (padrão: concursos-backup-<data>.tar.gz)")
    p.set_defaults(func=_backup)

    p = sub.add_parser("restaurar", help="Restaura um backup (com o servidor parado)")
    p.add_argument("arquivo")
    p.add_argument("--confirmar", action="store_true", help="Confirma a substituição dos dados atuais")
    p.set_defaults(func=_restaurar)

    p = sub.add_parser("recalcular", help="Refaz resultados, simulados e cartões FSRS a partir das tentativas")
    p.set_defaults(func=_recalcular)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ErroDominio as e:
        print(f"Erro: {e.mensagem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
