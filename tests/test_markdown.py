from __future__ import annotations

import pytest

from app.markdown import renderizar


def r(texto: str) -> str:
    return str(renderizar(texto))


def test_formulas_inline():
    assert '<span class="math inline">x^2</span>' in r(r"Seja \(x^2\) positivo")
    assert '<span class="math inline">a+b</span>' in r("Seja $a+b$ a soma")
    assert '<span class="math inline">a &lt; b</span>' in r(r"\(a < b\)")


def test_formulas_em_bloco():
    assert '<div class="math block">\\frac{a}{b}</div>' in r("\\[\n\\frac{a}{b}\n\\]")
    assert '<div class="math block">\\sum_i x_i</div>' in r("$$\n\\sum_i x_i\n$$")
    assert '<div class="math block">E=mc^2</div>' in r(r"\[ E=mc^2 \]")
    assert '<div class="math block">z</div>' in r("veja $$z$$ aqui")


@pytest.mark.parametrize(
    "texto",
    [
        "R$ 1.000,00 e R$ 2.000,00",
        "R$100 e R$200",
        "de R$ 5 a R$ 10, ou seja, $5 por $6",
        "custa $5 por x$ de desconto",
        "Preço: R$1.234,56 (até R$2 mil); taxa de 5% e R$3.",
        "| Item | Valor |\n|---|---|\n| A | R$ 10 |\n| B | R$ 20 |",
    ],
)
def test_valores_monetarios_nao_viram_formula(texto):
    html = r(texto)
    assert "math" not in html
    assert html.count("$") == texto.count("$")


def test_cifrao_escapado_e_literal():
    html = r(r"custa \$5 e \$x\$ nada")
    assert "math" not in html and html.count("$") == 3


def test_dolar_nao_abre_formula_com_digito_mas_parenteses_sim():
    assert "math" not in r("$2x+1$")
    assert '<span class="math inline">2x+1</span>' in r(r"\(2x+1\)")


def test_tex_invalido_e_preservado_como_texto():
    html = r(r"\(\frac{a}{\)")
    assert '<span class="math inline">\\frac{a}{</span>' in html


def test_tabelas_gfm_com_formula_e_alinhamento():
    html = r("| a | b |\n|:--|--:|\n| \\(y\\) | R$ 5 |")
    assert "<table>" in html and '<span class="math inline">y</span>' in html
    assert 'style="text-align:right"' in html and "R$ 5" in html


def test_imagens_de_asset_e_externas():
    html = r("![Gráfico](asset:12) ![x](https://exemplo.com/a.png)")
    assert '<img src="/assets/12" alt="Gráfico"' in html
    assert "exemplo.com" not in html and "imagem externa não exibida" in html


@pytest.mark.parametrize(
    "texto",
    [
        "<script>alert(1)</script>",
        "<img src=x onerror=alert(1)>",
        "[clique](javascript:alert(1))",
        '<span class="math inline" onclick="x()">a</span>',
        "<iframe src='https://x'></iframe>",
        '<div class="cronometro">falso</div>',
        "![a](asset:1\" onerror=\"alert(1))",
        r"\(</span><script>alert(1)</script>\)",
    ],
)
def test_sanitizacao(texto):
    import re

    html = r(texto)
    # HTML bruto é desativado: vira texto escapado. Nenhuma tag real pode carregar algo perigoso.
    tags = re.findall(r"<[a-zA-Z][^>]*>", html)
    assert not any(t.lower().startswith(("<script", "<iframe")) for t in tags)
    assert not any(re.search(r"\bon\w+\s*=|javascript:|cronometro", t, re.I) for t in tags), tags


def test_links_e_vazio():
    assert 'rel="noopener noreferrer nofollow"' in r("[site](https://exemplo.com)")
    assert r("") == "" and str(renderizar(None)) == ""
