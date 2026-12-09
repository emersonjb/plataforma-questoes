"""Infraestrutura da interface web: sessão por cookie, CSRF, templates e mensagens."""
from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, URLSafeTimedSerializer
from jinja2 import pass_context
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Conta
from app.http import RotaTransacional, get_db
from app.markdown import previa, renderizar_bloco
from app.services import config_global, contas
from app.services.erros import ErroDominio, SemPermissao
from app.services.questoes import descricao_origem
from app.tempo import agora, como_utc

RAIZ = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(RAIZ / "templates"))

# Menu por papel: grupos (título ou None, itens). Cada item é (rótulo, URL, principal);
# os principais também aparecem na barra do topo em telas largas.
Menu = list[tuple[str | None, list[tuple[str, str, bool]]]]
MENUS: dict[str, Menu] = {
    "aluno": [
        (None, [("Início", "/", True)]),
        ("Praticar", [("Estudar", "/estudar", True), ("Revisar erros", "/revisar", True), ("Simulados", "/simulados", True), ("Listas", "/listas", False)]),
        ("Acompanhar", [("Revisões", "/revisoes", True), ("Resumos", "/resumos", False), ("Conversas", "/conversas", False), ("Estatísticas", "/estatisticas", False), ("Fichas", "/fichas", False)]),
        ("Organizar", [("Editais", "/editais", False), ("Recursos", "/recursos", False)]),
        (None, [("Conta", "/conta", False)]),
    ],
    "professor": [
        (None, [("Início", "/", True)]),
        ("Acompanhar", [("Pedidos de ajuda", "/pedidos", True), ("Conversas", "/conversas", True), ("Recursos", "/recursos", True)]),
        ("Organizar", [("Editais", "/editais", True), ("Listas", "/listas", False)]),
        (None, [("Conta", "/conta", False)]),
    ],
    "admin": [
        (None, [("Início", "/", True)]),
        ("Administração", [("Contas", "/admin/contas", True), ("Convites", "/admin/convites", True), ("Parâmetros", "/admin/config", True)]),
        (None, [("Conta", "/conta", False)]),
    ],
}


def item_ativo(caminho: str, url: str) -> bool:
    """O item de menu da seção atual: a própria página ou uma página dentro dela."""
    return caminho == url or (url != "/" and caminho.startswith(url + "/"))


def estatico(caminho: str) -> str:
    """URL de um arquivo de /static com a versão (data de modificação) na query.

    Sem isso o navegador continua usando o CSS e o JS antigos depois de uma atualização.
    """
    try:
        versao = int((RAIZ / "static" / caminho).stat().st_mtime)
    except OSError:
        return f"/static/{caminho}"
    return f"/static/{caminho}?v={versao}"


COOKIE_SESSAO = "sessao"
COOKIE_CSRF = "csrf"
COOKIE_FLASH = "flash"
SESSAO_MAX_S = 30 * 24 * 3600


def novo_router(**kw) -> APIRouter:
    return APIRouter(route_class=RotaTransacional, default_response_class=HTMLResponse, include_in_schema=False, **kw)


class Redirecionar(Exception):
    def __init__(self, url: str):
        self.url = url


# --------------------------------------------------------------------------- sessão


def _assinador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="sessao-web")


def iniciar_sessao(resposta: Response, conta: Conta) -> None:
    valor = _assinador().dumps({"c": conta.id, "s": contas.impressao_sessao(conta)})
    resposta.set_cookie(COOKIE_SESSAO, valor, max_age=SESSAO_MAX_S, httponly=True, samesite="lax")


def encerrar_sessao(resposta: Response) -> None:
    resposta.delete_cookie(COOKIE_SESSAO)


def conta_opcional(request: Request, db: Annotated[Session, Depends(get_db)]) -> Conta | None:
    bruto = request.cookies.get(COOKIE_SESSAO)
    if not bruto:
        return None
    try:
        dados = _assinador().loads(bruto, max_age=SESSAO_MAX_S)
    except BadSignature:
        return None
    conta = db.get(Conta, dados.get("c"))
    if conta is None or not conta.ativa or contas.impressao_sessao(conta) != dados.get("s"):
        return None
    request.state.conta = conta
    request.state.conta_id = conta.id
    return conta


def conta_logada(request: Request, conta: Annotated[Conta | None, Depends(conta_opcional)]) -> Conta:
    if conta is None:
        destino = request.url.path
        if request.url.query:
            destino += "?" + request.url.query
        raise Redirecionar("/entrar?proximo=" + quote(destino, safe=""))
    return conta


def exigir_papel(*papeis: str):
    def dep(conta: Annotated[Conta, Depends(conta_logada)]) -> Conta:
        if conta.papel not in papeis:
            raise SemPermissao("Esta página não está disponível para a sua conta")
        return conta

    return dep


# --------------------------------------------------------------------------- CSRF


async def verificar_csrf(request: Request) -> None:
    """Double-submit: o cookie `csrf` deve bater com o campo do formulário ou o cabeçalho HTMX."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cookie = request.cookies.get(COOKIE_CSRF)
    enviado = request.headers.get("x-csrf-token")
    if not enviado:
        tipo = request.headers.get("content-type", "")
        if tipo.startswith(("application/x-www-form-urlencoded", "multipart/form-data")):
            enviado = (await request.form()).get("csrf")
    if not cookie or not enviado or not secrets.compare_digest(str(cookie), str(enviado)):
        raise SemPermissao("Sessão do formulário expirada. Recarregue a página e tente de novo.", "csrf")


# --------------------------------------------------------------------------- templates


def _formatar_dt(valor: datetime | None, fuso: str, formato: str = "%d/%m/%Y %H:%M") -> str:
    if valor is None:
        return "—"
    return como_utc(valor).astimezone(ZoneInfo(fuso)).strftime(formato)


@pass_context
def _filtro_dt(ctx, valor: datetime | None, formato: str = "%d/%m/%Y %H:%M") -> str:
    return _formatar_dt(valor, ctx.get("fuso", "America/Sao_Paulo"), formato)


@pass_context
def _filtro_data(ctx, valor: datetime | None) -> str:
    return _formatar_dt(valor, ctx.get("fuso", "America/Sao_Paulo"), "%d/%m/%Y")


def _filtro_pct(valor: float | None, casas: int = 0) -> str:
    if valor is None:
        return "—"
    return f"{valor * 100:.{casas}f}%".replace(".", ",")


def _filtro_mmss(segundos: float | int | None) -> str:
    """Tempo por questão (§6.14): "1:05"; a partir de uma hora, "1:02:05"; sem medida, "—"."""
    if segundos is None:
        return "—"
    s = int(round(segundos))
    h, m = divmod(s, 3600)
    m, s = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _filtro_num(valor: float | int | None, casas: int = 1) -> str:
    if valor is None:
        return "—"
    if float(valor).is_integer():
        return str(int(valor))
    return f"{valor:.{casas}f}".replace(".", ",")


def _filtro_tamanho(valor: int | None) -> str:
    if valor is None:
        return "—"
    if valor < 1024:
        return f"{valor} B"
    if valor < 1024 * 1024:
        return f"{valor / 1024:.0f} KB"
    return f"{valor / (1024 * 1024):.1f} MB".replace(".", ",")


def plural(n: int, um: str, varios: str) -> str:
    """A palavra concordando com a contagem: `plural(1, "lista", "listas")` → "lista"."""
    return um if abs(n) == 1 else varios


def contagem(n: int, um: str, varios: str) -> str:
    """Número e palavra: `contagem(3, "lista", "listas")` → "3 listas"."""
    return f"{n} {plural(n, um, varios)}"


def _filtro_andamento(ciclo: dict) -> float:
    """Fração já decorrida de um ciclo (0 a 1), para a régua do ciclo no início."""
    inicio, fim = como_utc(ciclo["inicio"]), como_utc(ciclo["fim"])
    total = (fim - inicio).total_seconds()
    return min(1.0, max(0.0, (agora() - inicio).total_seconds() / total)) if total > 0 else 1.0


templates.env.filters["andamento"] = _filtro_andamento

_DIAS = ("Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo")
_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")


@pass_context
def _hoje_extenso(ctx) -> str:
    """"Quinta-feira, 3 de dezembro", no fuso da instância."""
    d = agora().astimezone(ZoneInfo(ctx.get("fuso", "America/Sao_Paulo")))
    return f"{_DIAS[d.weekday()]}, {d.day} de {_MESES[d.month - 1]}"


templates.env.globals["hoje_extenso"] = _hoje_extenso
templates.env.filters["plural"] = plural
templates.env.filters["contagem"] = contagem
templates.env.filters["md"] = renderizar_bloco
templates.env.globals["item_ativo"] = item_ativo
templates.env.globals["estatico"] = estatico
templates.env.filters["previa"] = previa
templates.env.globals["origem_questao"] = descricao_origem
templates.env.filters["dt"] = _filtro_dt
templates.env.filters["data"] = _filtro_data
templates.env.filters["pct"] = _filtro_pct
templates.env.filters["num"] = _filtro_num
templates.env.filters["mmss"] = _filtro_mmss
templates.env.filters["tamanho"] = _filtro_tamanho


def _contadores_aluno(db: Session, conta: Conta) -> dict[str, int]:
    """Números do trilho de navegação do aluno (só leituras): revisões vencidas, listas a fazer,
    correções não lidas e mensagens novas do professor."""
    from sqlalchemy import select

    from app.db.models import Ciclo, Correcao, Edital
    from app.services import chat, listas, revisao

    editais = list(db.scalars(select(Edital).where(Edital.aluno_id == conta.id, Edital.arquivado.is_(False))))
    nao_lidas = db.scalars(
        select(Correcao).join(Ciclo, Ciclo.id == Correcao.ciclo_id).join(Edital, Edital.id == Ciclo.edital_id)
        .where(Edital.aluno_id == conta.id, Correcao.status == "publicada", Correcao.lida_em.is_(None))
    ).all()
    return {
        "/revisar": sum(revisao.fila(db, conta.id, e)["vencidas"] for e in editais),
        "/listas": sum(len(listas.a_fazer(db, conta, e)) for e in editais),
        "/revisoes": len(nao_lidas),
        "/conversas": sum(chat.novas_do_professor(db, e) for e in editais),
    }


def render(request: Request, nome: str, status_code: int = 200, **ctx: Any) -> HTMLResponse:
    db: Session | None = getattr(request.state, "db", None)
    csrf = request.cookies.get(COOKIE_CSRF)
    novo_csrf = csrf is None
    if novo_csrf:
        csrf = secrets.token_urlsafe(24)
    flash = request.cookies.get(COOKIE_FLASH)
    conta = getattr(request.state, "conta", None)
    contexto = {
        "conta": conta,
        "menu": MENUS.get(conta.papel, []) if conta is not None else [],
        "csrf": csrf,
        "fuso": config_global.fuso(db) if db is not None else "America/Sao_Paulo",
        "flash": unquote(flash) if flash else None,
        "htmx": request.headers.get("hx-request") == "true",
        "contadores": {},
        **ctx,
    }
    if conta is not None and conta.papel == "aluno" and db is not None and not contexto["htmx"]:
        try:
            contexto["contadores"] = _contadores_aluno(db, conta)
        except Exception:  # o trilho nunca derruba a página
            contexto["contadores"] = {}
    resposta = templates.TemplateResponse(request, nome, contexto, status_code=status_code)
    if novo_csrf:
        resposta.set_cookie(COOKIE_CSRF, csrf, httponly=False, samesite="lax")
    if flash:
        resposta.delete_cookie(COOKIE_FLASH)
    return resposta


def redirecionar(url: str, flash: str | None = None) -> RedirectResponse:
    resposta = RedirectResponse(url, status_code=303)
    if flash:
        resposta.set_cookie(COOKIE_FLASH, quote(flash), max_age=60, httponly=True, samesite="lax")
    return resposta


def destino_seguro(proximo: str | None, padrao: str = "/") -> str:
    """Só aceita caminhos locais como destino pós-login."""
    if proximo and proximo.startswith("/") and not proximo.startswith("//") and "\\" not in proximo:
        return proximo
    return padrao


def erro_de_formulario(request: Request, e: ErroDominio) -> str:
    """Desfaz escritas parciais e devolve a mensagem para reexibir o formulário."""
    request.state.db.rollback()
    return e.mensagem


Db = Annotated[Session, Depends(get_db)]
ContaOpcional = Annotated[Conta | None, Depends(conta_opcional)]
Logado = Annotated[Conta, Depends(conta_logada)]
Leitor = Annotated[Conta, Depends(exigir_papel("aluno", "professor"))]
AlunoWeb = Annotated[Conta, Depends(exigir_papel("aluno"))]
ProfessorWeb = Annotated[Conta, Depends(exigir_papel("professor"))]
AdminWeb = Annotated[Conta, Depends(exigir_papel("admin"))]
Csrf = Depends(verificar_csrf)
