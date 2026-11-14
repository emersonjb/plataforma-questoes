"""Renderização segura de Markdown (SPEC §5, "Conteúdo rico").

CommonMark + tabelas GFM + fórmulas LaTeX + imagens `asset:<id>`. O servidor preserva o TeX
em elementos marcados (`.math`); o KaTeX, servido localmente, renderiza no navegador.
"""
from __future__ import annotations

import re
from html import escape

import nh3
from markdown_it import MarkdownIt
from markupsafe import Markup
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.texmath import texmath_plugin

_ASSET = re.compile(r"^asset:(\d+)$")
PREFIXO_ASSET_WEB = "/assets/"


def _sem_formula_iniciada_por_digito(md: MarkdownIt) -> None:
    """`$` seguido de dígito nunca abre fórmula: `R$100 e R$200` e `$5 por $6` ficam como texto.

    (Com `allow_space=False`, o `$` seguido de espaço já não abre.) Efeito colateral aceito:
    com `$`, uma fórmula não pode começar por dígito; usa-se `\\(2x+1\\)`.
    """
    for regra in md.inline.ruler.__rules__:
        if regra.name == "math_inline" and "dollarmath" in regra.fn.__module__:
            original = regra.fn

            def filtrada(state, silent, _original=original):
                pos = state.pos
                if state.src[pos] == "$":
                    seguinte = pos + 2 if state.src.startswith("$$", pos) else pos + 1
                    if seguinte < state.posMax and state.src[seguinte].isdigit():
                        return False
                return _original(state, silent)

            regra.fn = filtrada
            md.inline.ruler.__compile__()
            return
    raise RuntimeError("regra math_inline do dollarmath não encontrada")


def _inline(self, tokens, idx, options, env) -> str:
    return f'<span class="math inline">{escape(tokens[idx].content.strip())}</span>'


def _bloco(self, tokens, idx, options, env) -> str:
    tex = tokens[idx].content.strip()
    if tokens[idx].type == "math_block_eqno" and tokens[idx].info:
        tex += rf" \tag{{{tokens[idx].info}}}"
    return f'<div class="math block">{escape(tex)}</div>\n'


def _imagem(self, tokens, idx, options, env) -> str:
    token = tokens[idx]
    m = _ASSET.match(token.attrGet("src") or "")
    alt = escape(token.content or "")
    if not m:
        # Sem CDN nem rastreamento: só imagens enviadas à instância são exibidas.
        return f"<em>[imagem externa não exibida: {alt}]</em>"
    return f'<img src="{PREFIXO_ASSET_WEB}{m.group(1)}" alt="{alt}" loading="lazy">'


def _criar() -> MarkdownIt:
    md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table")
    md.use(dollarmath_plugin, allow_space=False, allow_digits=False, double_inline=True, allow_labels=False)
    md.use(texmath_plugin, delimiters="brackets")
    _sem_formula_iniciada_por_digito(md)
    md.add_render_rule("math_inline", _inline)
    for tipo in ("math_inline_double", "math_block", "math_block_eqno", "math_block_label"):
        md.add_render_rule(tipo, _bloco)
    md.add_render_rule("image", _imagem)
    return md


_md = _criar()

_TAGS = {
    "p", "br", "hr", "em", "strong", "code", "pre", "blockquote", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "a", "img", "span", "div",
    "table", "thead", "tbody", "tr", "th", "td",
}  # fmt: skip
_ATRIBUTOS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "loading"},
    "th": {"style"},
    "td": {"style"},
    "ol": {"start"},
    "code": {"class"},
}
# Apenas as classes necessárias à marcação de fórmulas.
_CLASSES = {"span": {"math", "inline"}, "div": {"math", "block"}}


def _filtro_atributo(tag: str, atributo: str, valor: str) -> str | None:
    if tag == "img" and atributo == "src":
        return valor if re.fullmatch(rf"{PREFIXO_ASSET_WEB}\d+", valor) else None
    if tag == "code" and atributo == "class":
        return valor if re.fullmatch(r"language-[\w+-]+", valor) else None
    return valor


def renderizar(texto: str | None) -> Markup:
    """Markdown → HTML sanitizado."""
    if not texto:
        return Markup("")
    html = _md.render(texto)
    limpo = nh3.clean(
        html,
        tags=_TAGS,
        attributes=_ATRIBUTOS,
        allowed_classes=_CLASSES,
        attribute_filter=_filtro_atributo,
        filter_style_properties={"text-align"},
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    )
    return Markup(limpo)


def renderizar_bloco(texto: str | None) -> Markup:
    """HTML embrulhado em `.md`, pronto para os templates."""
    return Markup('<div class="md">') + renderizar(texto) + Markup("</div>")


def previa(texto: str | None, limite: int = 120) -> Markup:
    """Prévia de uma linha para listas: só texto, com as fórmulas preservadas inteiras (o KaTeX as
    renderiza) e sem a sintaxe do Markdown. Nunca corta no meio de uma fórmula."""
    if not texto:
        return Markup("")
    partes: list[str] = []
    usado = 0
    cortado = False

    def texto_simples(valor: str) -> None:
        nonlocal usado, cortado
        valor = " ".join(valor.split())
        if not valor or cortado:
            return
        if partes and not partes[-1].endswith(" "):
            valor = " " + valor if valor[0] not in ".,;:!?)" and not partes[-1].endswith("(") else valor
        resto = limite - usado
        if len(valor) > resto:
            valor = valor[:resto].rsplit(" ", 1)[0] if " " in valor[:resto] else valor[:resto]
            cortado = True
        partes.append(escape(valor))
        usado += len(valor)

    def formula(tex: str) -> None:
        nonlocal usado, cortado
        if cortado:
            return
        if usado >= limite:
            cortado = True
            return
        if partes and not partes[-1].endswith((" ", "(")):
            partes.append(" ")
        partes.append(f'<span class="math inline">{escape(tex.strip())}</span>')
        usado += max(3, len(tex) // 2)  # uma fórmula renderizada ocupa menos que o seu TeX

    def percorrer(tokens) -> None:
        for token in tokens:
            if cortado:
                return
            if token.type in ("math_inline", "math_inline_double", "math_block", "math_block_eqno", "math_block_label"):
                formula(token.content)
            elif token.type == "image":
                texto_simples("[imagem]")
            elif token.type in ("text", "code_inline", "code_block", "fence"):
                texto_simples(token.content)
            elif token.type in ("softbreak", "hardbreak"):
                if partes and not partes[-1].endswith(" "):
                    partes.append(" ")
            elif token.children:
                percorrer(token.children)

    percorrer(_md.parse(texto))
    html = "".join(partes).strip()
    if cortado:
        html += "…"
    return Markup(html)
