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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Operação da plataforma Concursos")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("criar-admin", help="Cria uma conta de administrador")
    p.add_argument("login")
    p.add_argument("--nome", default=None, help="Nome de exibição")
    p.add_argument("--senha", default=None, help="Senha (se omitida, é pedida no terminal)")
    p.set_defaults(func=_criar_admin)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ErroDominio as e:
        print(f"Erro: {e.mensagem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
