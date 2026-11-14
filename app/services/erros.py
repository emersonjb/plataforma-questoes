"""Erros de domínio, traduzidos por cada fachada (REST, MCP, web)."""
from __future__ import annotations


class ErroDominio(Exception):
    codigo = "erro"
    status = 400

    def __init__(self, mensagem: str, codigo: str | None = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        if codigo:
            self.codigo = codigo


class NaoEncontrado(ErroDominio):
    codigo = "nao_encontrado"
    status = 404


class SemPermissao(ErroDominio):
    codigo = "sem_permissao"
    status = 403


class NaoAutenticado(ErroDominio):
    codigo = "nao_autenticado"
    status = 401


class Conflito(ErroDominio):
    codigo = "conflito"
    status = 409


class Invalido(ErroDominio):
    codigo = "invalido"
    status = 422
