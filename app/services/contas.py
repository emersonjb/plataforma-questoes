"""Contas, senhas, tokens de API, convites e administração (SPEC §4)."""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conta, Convite, TokenApi
from app.services import config_global
from app.services.erros import Conflito, Invalido, NaoAutenticado, NaoEncontrado, SemPermissao
from app.tempo import agora

_hasher = PasswordHasher()
_LOGIN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
SENHA_MIN = 8
PAPEIS_CADASTRO = ("aluno", "professor")


def _sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def _validar_senha(senha: str) -> None:
    if len(senha) < SENHA_MIN:
        raise Invalido(f"A senha deve ter pelo menos {SENHA_MIN} caracteres")


def _exigir_admin(ator: Conta) -> None:
    if ator.papel != "admin":
        raise SemPermissao("Ação restrita ao administrador")


def conta_publica(conta: Conta) -> dict:
    return {
        "id": conta.id,
        "papel": conta.papel,
        "login": conta.login,
        "nome_exibicao": conta.nome_exibicao,
        "ativa": conta.ativa,
        "tem_senha": conta.senha_hash is not None,
        "criado_em": conta.criado_em,
    }


# --------------------------------------------------------------------------- cadastro


def _criar_conta(db: Session, papel: str, login: str, nome_exibicao: str, senha: str | None) -> Conta:
    login = (login or "").strip().lower()
    nome_exibicao = (nome_exibicao or "").strip()
    if not _LOGIN_RE.match(login):
        raise Invalido(
            "Login inválido: use de 3 a 64 caracteres entre letras minúsculas, dígitos, ponto, hífen e sublinhado"
        )
    if not nome_exibicao:
        raise Invalido("Informe o nome de exibição")
    if senha is not None:
        _validar_senha(senha)
    if db.scalar(select(Conta).where(Conta.login == login)) is not None:
        raise Conflito("Já existe uma conta com esse login", "login_em_uso")
    conta = Conta(
        papel=papel,
        login=login,
        nome_exibicao=nome_exibicao[:120],
        senha_hash=_hasher.hash(senha) if senha else None,
    )
    db.add(conta)
    db.flush()
    return conta


def cadastrar(
    db: Session,
    *,
    papel: str,
    login: str,
    nome_exibicao: str,
    senha: str | None = None,
    codigo_convite: str | None = None,
) -> tuple[Conta, str]:
    """Cadastro público. Devolve a conta e o token de API inicial (em claro, exibido uma vez)."""
    if papel not in PAPEIS_CADASTRO:
        raise Invalido("Papel deve ser 'aluno' ou 'professor'")
    senha = senha or None
    convite: Convite | None = None
    if not config_global.obter(db, "cadastro_aberto"):
        if not codigo_convite:
            raise SemPermissao("O cadastro está fechado: informe um código de convite", "convite_obrigatorio")
        convite = db.scalar(select(Convite).where(Convite.codigo_hash == _sha256(codigo_convite.strip())))
        if convite is None or convite.usado_em is not None:
            raise SemPermissao("Convite inválido ou já utilizado", "convite_invalido")
        if convite.expira_em is not None and convite.expira_em <= agora():
            raise SemPermissao("Convite expirado", "convite_invalido")
    conta = _criar_conta(db, papel, login, nome_exibicao, senha)
    if convite is not None:
        convite.usado_por = conta.id
        convite.usado_em = agora()
    _, claro = criar_token(db, conta, "inicial")
    return conta, claro


def criar_admin(db: Session, login: str, senha: str, nome_exibicao: str | None = None) -> Conta:
    if not senha:
        raise Invalido("O administrador precisa de senha")
    return _criar_conta(db, "admin", login, nome_exibicao or "Administrador", senha)


def garantir_admin_inicial(db: Session, login: str | None, senha: str | None) -> Conta | None:
    """Cria o primeiro admin a partir das variáveis de ambiente, se ainda não houver nenhum."""
    if not login or not senha:
        return None
    if db.scalar(select(Conta).where(Conta.papel == "admin")) is not None:
        return None
    return criar_admin(db, login, senha)


# --------------------------------------------------------------------------- autenticação


def autenticar_senha(db: Session, login: str, senha: str) -> Conta:
    conta = db.scalar(select(Conta).where(Conta.login == (login or "").strip().lower()))
    erro = NaoAutenticado("Login ou senha incorretos", "credenciais_invalidas")
    if conta is None or conta.senha_hash is None or not conta.ativa:
        raise erro
    try:
        _hasher.verify(conta.senha_hash, senha or "")
    except (Argon2Error, InvalidHashError):
        raise erro from None
    if _hasher.check_needs_rehash(conta.senha_hash):
        conta.senha_hash = _hasher.hash(senha)
    return conta


def autenticar_token(db: Session, token: str) -> Conta:
    erro = NaoAutenticado("Token inválido ou revogado", "token_invalido")
    if not token:
        raise erro
    registro = db.scalar(select(TokenApi).where(TokenApi.hash == _sha256(token)))
    if registro is None or registro.revogado_em is not None or not registro.conta.ativa:
        raise erro
    momento = agora()
    # Evita uma escrita por requisição: atualiza no máximo uma vez por minuto.
    if registro.ultimo_uso_em is None or momento - registro.ultimo_uso_em > timedelta(minutes=1):
        registro.ultimo_uso_em = momento
    return registro.conta


def impressao_sessao(conta: Conta) -> str:
    """Muda quando a senha muda: invalida cookies de sessão antigos."""
    return _sha256(conta.senha_hash or "")[:16]


def definir_senha(db: Session, conta: Conta, nova: str, atual: str | None = None) -> None:
    if conta.senha_hash is not None:
        try:
            _hasher.verify(conta.senha_hash, atual or "")
        except (Argon2Error, InvalidHashError):
            raise SemPermissao("Senha atual incorreta", "senha_incorreta") from None
    _validar_senha(nova)
    conta.senha_hash = _hasher.hash(nova)
    db.flush()


# --------------------------------------------------------------------------- tokens


def token_publico(t: TokenApi) -> dict:
    return {
        "id": t.id,
        "nome": t.nome,
        "prefixo": t.prefixo,
        "criado_em": t.criado_em,
        "ultimo_uso_em": t.ultimo_uso_em,
        "revogado_em": t.revogado_em,
    }


def criar_token(db: Session, conta: Conta, nome: str) -> tuple[TokenApi, str]:
    nome = (nome or "").strip()[:120] or "sem nome"
    claro = "cq_" + secrets.token_urlsafe(32)
    registro = TokenApi(conta_id=conta.id, nome=nome, hash=_sha256(claro), prefixo=claro[:10])
    db.add(registro)
    db.flush()
    return registro, claro


def listar_tokens(db: Session, conta: Conta, incluir_revogados: bool = False) -> list[TokenApi]:
    q = select(TokenApi).where(TokenApi.conta_id == conta.id).order_by(TokenApi.id.desc())
    if not incluir_revogados:
        q = q.where(TokenApi.revogado_em.is_(None))
    return list(db.scalars(q))


def revogar_token(db: Session, conta: Conta, token_id: int) -> None:
    registro = db.get(TokenApi, token_id)
    if registro is None or registro.conta_id != conta.id:
        raise NaoEncontrado("Token não encontrado")
    if registro.revogado_em is None:
        registro.revogado_em = agora()
    db.flush()


# --------------------------------------------------------------------------- administração


def listar_contas(db: Session, ator: Conta, papel: str | None = None) -> list[Conta]:
    _exigir_admin(ator)
    q = select(Conta).order_by(Conta.login)
    if papel:
        q = q.where(Conta.papel == papel)
    return list(db.scalars(q))


def alterar_conta(
    db: Session, ator: Conta, conta_id: int, *, ativa: bool | None = None, nova_senha: str | None = None
) -> Conta:
    _exigir_admin(ator)
    conta = db.get(Conta, conta_id)
    if conta is None:
        raise NaoEncontrado("Conta não encontrada")
    if ativa is not None:
        if conta.id == ator.id and not ativa:
            raise Invalido("Você não pode desativar a própria conta")
        conta.ativa = ativa
    if nova_senha:
        _validar_senha(nova_senha)
        conta.senha_hash = _hasher.hash(nova_senha)
    db.flush()
    return conta


def convite_publico(c: Convite) -> dict:
    return {
        "id": c.id,
        "prefixo": c.prefixo,
        "criado_em": c.criado_em,
        "expira_em": c.expira_em,
        "usado_por": c.usado_por,
        "usado_em": c.usado_em,
    }


def criar_convite(db: Session, ator: Conta, expira_em: datetime | None = None) -> tuple[Convite, str]:
    _exigir_admin(ator)
    if expira_em is not None and expira_em <= agora():
        raise Invalido("A validade do convite deve estar no futuro")
    codigo = secrets.token_urlsafe(9)
    convite = Convite(codigo_hash=_sha256(codigo), prefixo=codigo[:4], criado_por=ator.id, expira_em=expira_em)
    db.add(convite)
    db.flush()
    return convite, codigo


def listar_convites(db: Session, ator: Conta) -> list[Convite]:
    _exigir_admin(ator)
    return list(db.scalars(select(Convite).order_by(Convite.id.desc())))


def buscar_conta_por_login(db: Session, login: str) -> Conta | None:
    return db.scalar(select(Conta).where(Conta.login == (login or "").strip().lower()))
