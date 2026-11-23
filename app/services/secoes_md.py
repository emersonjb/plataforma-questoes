"""Seções de um texto Markdown e a edição parcial por operações (SPEC §6.10.2, §6.10.3).

Funções puras, sem banco: as fichas usam este módulo para listar, ler e editar seções.

Seção: um título ATX (`#` a `######`, fora de bloco de código) e tudo o que vem até o próximo título
de mesmo nível ou superior, inclusive as subseções. A abertura é o texto antes do primeiro título.
Endereço: o caminho de títulos separados por " > ", completo ou só o final, desde que único.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.erros import Invalido

ABERTURA = "(abertura)"
SEPARADOR = " > "
MAX_OPERACOES = 50
REDUCAO_MAXIMA = 0.20
PISO_DA_TRAVA = 2000

_FECHO = re.compile(r"(^|\s+)#+$")


def passa_da_trava(tamanho_atual: int, tamanho_novo: int) -> bool:
    """True se a escrita encolhe o texto além do permitido sem `reducao_intencional` (§6.10.1, §6.10.3)."""
    return tamanho_atual >= PISO_DA_TRAVA and tamanho_novo < tamanho_atual * (1 - REDUCAO_MAXIMA)


# --------------------------------------------------------------------------- análise


def _nivel_titulo(linha: str) -> int:
    """Nível do título ATX (`## X` → 2), ou 0 se a linha não é título."""
    s = linha.lstrip(" ")
    if len(linha) - len(s) > 3:
        return 0
    n = len(s) - len(s.lstrip("#"))
    if 1 <= n <= 6 and (len(s) == n or s[n] in " \t"):
        return n
    return 0


def _texto_titulo(linha: str) -> str:
    s = linha.strip()
    s = s[len(s) - len(s.lstrip("#")):].strip()
    return _FECHO.sub("", s).strip()


def titulos(linhas: list[str]) -> list[tuple[int, int]]:
    """(índice, nível) dos títulos fora de blocos de código."""
    res: list[tuple[int, int]] = []
    cerca: str | None = None
    for i, linha in enumerate(linhas):
        s = linha.lstrip(" ")
        if s.startswith(("```", "~~~")):
            marca = s[:3]
            cerca = None if cerca == marca else (cerca or marca)
            continue
        if cerca is None and (nivel := _nivel_titulo(linha)):
            res.append((i, nivel))
    return res


@dataclass
class Secao:
    titulo: str  # sem os `#`; ABERTURA para o texto antes do primeiro título
    nivel: int  # 0 na abertura
    inicio: int  # linha do título (-1 na abertura, que não tem título)
    fim_proprio: int  # fim (exclusivo) do texto próprio: a primeira subseção, ou o fim da seção
    fim: int  # fim (exclusivo) da seção com as subseções
    caminho: list[str] = field(default_factory=list)
    pai: Secao | None = None

    @property
    def endereco(self) -> str:
        return SEPARADOR.join(self.caminho)

    @property
    def eh_abertura(self) -> bool:
        return self.nivel == 0


def _linhas(texto: str) -> list[str]:
    return texto.split("\n") if texto else []


def _juntar(linhas: list[str]) -> str:
    return "\n".join(linhas)


def analisar(linhas: list[str]) -> list[Secao]:
    """Abertura (sempre a primeira) e as seções, em ordem de documento."""
    tits = titulos(linhas)
    primeiro = tits[0][0] if tits else len(linhas)
    secoes = [Secao(ABERTURA, 0, -1, primeiro, primeiro, [ABERTURA])]
    pilha: list[Secao] = []
    for k, (i, nivel) in enumerate(tits):
        fim = next((j for j, n in tits[k + 1:] if n <= nivel), len(linhas))
        fim_proprio = tits[k + 1][0] if k + 1 < len(tits) else len(linhas)
        while pilha and pilha[-1].nivel >= nivel:
            pilha.pop()
        pai = pilha[-1] if pilha else None
        titulo = _texto_titulo(linhas[i])
        s = Secao(titulo, nivel, i, min(fim_proprio, fim), fim, (pai.caminho if pai else []) + [titulo], pai)
        secoes.append(s)
        pilha.append(s)
    return secoes


def _conteudo(linhas: list[str], s: Secao) -> list[str]:
    """Linhas da seção sem o título (texto próprio e subseções)."""
    return linhas[s.inicio + 1:s.fim]


def _tamanho(linhas: list[str]) -> int:
    return len(_juntar(linhas).strip("\n"))


def listar(texto: str) -> list[dict[str, Any]]:
    """Árvore das seções (em ordem de documento), com tamanhos. A abertura só entra se tiver texto."""
    linhas = _linhas(texto)
    res = []
    for s in analisar(linhas):
        if s.eh_abertura and not _juntar(linhas[:s.fim]).strip():
            continue
        res.append({
            "caminho": s.endereco,
            "nivel": s.nivel,
            "tamanho_proprio": _tamanho(linhas[s.inicio + 1:s.fim_proprio]),
            "tamanho_total": _tamanho(linhas[max(s.inicio, 0):s.fim]),
        })
    return res


# --------------------------------------------------------------------------- endereços


def _candidatas(secoes: list[Secao], ultimo: str) -> str:
    parecidas = [s.endereco for s in secoes if not s.eh_abertura and s.titulo == ultimo]
    todas = parecidas or [s.endereco for s in secoes if not s.eh_abertura]
    lista = "; ".join(todas[:20]) + ("; …" if len(todas) > 20 else "")
    return f" Seções: {lista}" if lista else " A ficha não tem seções."


def resolver(secoes: list[Secao], endereco: Any) -> tuple[Secao | None, str | None]:
    """Devolve (seção, erro). Aceita o caminho completo ou só o final dele, se único."""
    if not isinstance(endereco, str) or not endereco.strip():
        return None, "informe o endereço da seção (caminho de títulos separados por ' > ')"
    if endereco.strip() == ABERTURA:
        return secoes[0], None
    partes = [p.strip() for p in endereco.strip().split(SEPARADOR)]
    achadas = [s for s in secoes if not s.eh_abertura and s.caminho[-len(partes):] == partes]
    if not achadas:
        return None, f"a seção {endereco.strip()!r} não foi encontrada.{_candidatas(secoes, partes[-1])}"
    if len(achadas) > 1:
        return None, (f"o endereço {endereco.strip()!r} é ambíguo: " + "; ".join(s.endereco for s in achadas)
                      + ". Use mais do caminho.")
    return achadas[0], None


def ler(texto: str, enderecos: Any) -> list[dict[str, Any]]:
    """Texto de cada seção pedida (com título e subseções)."""
    if not isinstance(enderecos, list) or not enderecos:
        raise Invalido("Informe ao menos uma seção", "secao_invalida")
    linhas = _linhas(texto)
    secoes = analisar(linhas)
    res = []
    for e in enderecos:
        s, erro = resolver(secoes, e)
        if erro:
            raise Invalido(erro[0].upper() + erro[1:], "secao_invalida")
        res.append({"caminho": s.endereco, "texto": _juntar(linhas[max(s.inicio, 0):s.fim]).strip("\n")})
    return res


# --------------------------------------------------------------------------- operações


class _Falha(Exception):
    def __init__(self, motivo: str, codigo: str = "edicao_invalida"):
        super().__init__(motivo)
        self.motivo, self.codigo = motivo, codigo


def _texto_de(op: dict, chave: str, vazio_ok: bool = False) -> str:
    valor = op.get(chave)
    if not isinstance(valor, str) or (not vazio_ok and not valor.strip()):
        raise _Falha(f"{chave} deve ser um texto{'' if vazio_ok else ' não vazio'}")
    return valor


def _endereco(secoes: list[Secao], op: dict, chave: str) -> Secao:
    s, erro = resolver(secoes, op.get(chave))
    if erro:
        raise _Falha(f"{chave}: {erro}")
    return s


def _corpo(texto: str) -> list[str]:
    """Linhas de um texto enviado, sem linhas em branco nas pontas."""
    return _linhas(texto.strip("\n")) if texto.strip() else []


def _exigir_titulos_abaixo(corpo: list[str], nivel: int, onde: str) -> None:
    for i, n in titulos(corpo):
        if nivel == 0:
            raise _Falha(f"{onde} não pode ter títulos (a abertura fica antes do primeiro título): {corpo[i].strip()!r}")
        if n <= nivel:
            raise _Falha(
                f"o título {corpo[i].strip()!r} em {onde} tem de ser mais profundo (mais #) que o da seção "
                f"(nível {nivel})"
            )


def _separar_antes(linhas: list[str], k: int) -> list[str]:
    return [""] if k > 0 and linhas[k - 1].strip() else []


def _substituir(linhas: list[str], secoes: list[Secao], op: dict) -> tuple[list[str], str]:
    s = _endereco(secoes, op, "substituir_secao")
    texto = _texto_de(op, "texto", vazio_ok=True)
    corpo = _corpo(texto)
    _exigir_titulos_abaixo(corpo, s.nivel, "texto")
    antes = _tamanho(_conteudo(linhas, s))
    if not op.get("reducao_intencional") and passa_da_trava(antes, _tamanho(corpo)):
        raise _Falha(
            f"a seção {s.endereco!r} ficaria mais de {round(REDUCAO_MAXIMA * 100)}% menor ({antes} → "
            f"{_tamanho(corpo)} caracteres). Releia a seção e confira o que ficou de fora; para condensar de "
            "propósito, envie reducao_intencional: true na operação",
            "reducao_grande",
        )
    depois = s.fim < len(linhas)
    if s.eh_abertura:
        return corpo + ([""] if corpo and depois else []) + linhas[s.fim:], ABERTURA
    novo = [linhas[s.inicio]] + ([""] + corpo if corpo else []) + ([""] if depois else [])
    return linhas[:s.inicio] + novo + linhas[s.fim:], s.endereco


def _nova(linhas: list[str], secoes: list[Secao], op: dict) -> tuple[list[str], str]:
    titulo = _texto_de(op, "nova_secao").strip()
    if "\n" in titulo or SEPARADOR.strip() in titulo.split() or titulo.startswith("#") or titulo == ABERTURA:
        raise _Falha("nova_secao deve ser só o texto do título, numa linha, sem '#' no começo e sem ' > '")
    corpo = _corpo(_texto_de(op, "texto", vazio_ok=True)) if "texto" in op else []
    mae = _endereco(secoes, op, "dentro_de") if op.get("dentro_de") is not None else None
    irma = _endereco(secoes, op, "depois_de") if op.get("depois_de") is not None else None
    if mae is not None and mae.eh_abertura:
        raise _Falha("dentro_de não pode ser a abertura")
    if irma is not None and irma.eh_abertura:
        raise _Falha("depois_de não pode ser a abertura")
    if mae is not None:
        nivel = mae.nivel + 1
        if irma is not None and irma.pai is not mae:
            raise _Falha(f"depois_de ({irma.endereco!r}) não é subseção direta de {mae.endereco!r}")
    elif irma is not None:
        nivel, mae = irma.nivel, irma.pai
    else:
        nivel = 2
    if nivel > 6:
        raise _Falha("o Markdown tem no máximo 6 níveis de título")
    _exigir_titulos_abaixo(corpo, nivel, "texto")
    k = irma.fim if irma is not None else (mae.fim if mae is not None else len(linhas))
    antes = _separar_antes(linhas, k)
    bloco = antes + ["#" * nivel + " " + titulo] + ([""] + corpo if corpo else [])
    if k < len(linhas):
        bloco.append("")
    novas = linhas[:k] + bloco + linhas[k:]
    depois = analisar(novas)
    nova = next(x for x in depois if x.inicio == k + len(antes))
    if any(x is not nova and x.pai is nova.pai and x.titulo == titulo for x in depois if not x.eh_abertura):
        raise _Falha(f"já existe a seção {titulo!r} nesse nível ({nova.endereco!r})")
    return novas, nova.endereco


def _acrescentar(linhas: list[str], secoes: list[Secao], op: dict) -> tuple[list[str], str]:
    corpo = _corpo(_texto_de(op, "acrescentar"))
    if op.get("secao") is None:
        k = len(linhas)
        while k > 0 and not linhas[k - 1].strip():
            k -= 1
        novas = linhas[:k] + corpo + linhas[k:]
        return novas, _secao_da_linha(novas, k)
    s = _endereco(secoes, op, "secao")
    _exigir_titulos_abaixo(corpo, s.nivel, "acrescentar")
    k = s.fim_proprio
    while k > s.inicio + 1 and not linhas[k - 1].strip():
        k -= 1
    bloco = corpo + ([""] if k == s.fim_proprio and k < len(linhas) else [])
    if s.inicio >= 0 and k == s.inicio + 1:  # seção sem texto próprio: uma linha em branco após o título
        bloco = [""] + bloco
    return linhas[:k] + bloco + linhas[k:], s.endereco


def _remover(linhas: list[str], secoes: list[Secao], op: dict) -> tuple[list[str], str]:
    s = _endereco(secoes, op, "remover_secao")
    return linhas[:max(s.inicio, 0)] + linhas[s.fim:], s.endereco


def _ocorrencias(texto: str, trecho: str) -> list[int]:
    """Posições, inclusive sobrepostas: o trecho tem de identificar um único lugar."""
    res, i = [], texto.find(trecho)
    while i != -1:
        res.append(i)
        i = texto.find(trecho, i + 1)
    return res


def _trocar(linhas: list[str], secoes: list[Secao], op: dict) -> tuple[list[str], str]:
    trocar = _texto_de(op, "trocar")
    por = _texto_de(op, "por", vazio_ok=True)
    s = _endereco(secoes, op, "secao") if op.get("secao") is not None else None
    a, b = (max(s.inicio, 0), s.fim) if s else (0, len(linhas))
    trecho = _juntar(linhas[a:b])
    posicoes = _ocorrencias(trecho, trocar)
    onde = f"na seção {s.endereco!r}" if s else "na ficha"
    if not posicoes:
        raise _Falha(f"o trecho de trocar não foi encontrado {onde} (a comparação é literal, com espaços e quebras de linha)")
    if len(posicoes) > 1:
        raise _Falha(f"o trecho de trocar aparece {len(posicoes)} vezes {onde}; inclua mais contexto para ele ficar único")
    novo_trecho = trecho[:posicoes[0]] + por + trecho[posicoes[0] + len(trocar):]
    novas = linhas[:a] + _linhas(novo_trecho) + linhas[b:]
    return novas, _secao_da_linha(novas, a + trecho[:posicoes[0]].count("\n"))


def _secao_da_linha(linhas: list[str], i: int) -> str:
    """Endereço da seção mais interna que contém a linha `i`."""
    dentro = [x for x in analisar(linhas) if max(x.inicio, 0) <= i < x.fim]
    return dentro[-1].endereco if dentro else ABERTURA


_OPERACOES = {
    "substituir_secao": ({"substituir_secao", "texto", "reducao_intencional"}, {"substituir_secao", "texto"}, _substituir),
    "nova_secao": ({"nova_secao", "texto", "dentro_de", "depois_de"}, {"nova_secao"}, _nova),
    "acrescentar": ({"acrescentar", "secao"}, {"acrescentar"}, _acrescentar),
    "remover_secao": ({"remover_secao"}, {"remover_secao"}, _remover),
    "trocar": ({"trocar", "por", "secao"}, {"trocar", "por"}, _trocar),
}


def aplicar(texto: str, operacoes: Any) -> tuple[str, list[dict[str, Any]]]:
    """Aplica as operações em ordem; a primeira que falhar invalida todas.

    Devolve o texto novo e as seções afetadas, com o tamanho final (§6.10.4).
    """
    if not isinstance(operacoes, list) or not operacoes:
        raise Invalido("Informe ao menos uma operação", "edicao_invalida")
    if len(operacoes) > MAX_OPERACOES:
        raise Invalido(f"No máximo {MAX_OPERACOES} operações por chamada", "edicao_invalida")
    linhas = _linhas(texto)
    afetadas: list[tuple[str, bool]] = []  # (endereço, removida)
    for n, op in enumerate(operacoes, 1):
        chaves = set(op) if isinstance(op, dict) else set()
        nome = next((k for k in _OPERACOES if k in chaves), None)
        try:
            if nome is None or sum(k in chaves for k in _OPERACOES) > 1:
                raise _Falha("use uma das operações: " + ", ".join(_OPERACOES))
            permitidas, obrigatorias, fn = _OPERACOES[nome]
            if not obrigatorias <= chaves or not chaves <= permitidas:
                raise _Falha(f"{nome} aceita {', '.join(sorted(permitidas))} (obrigatórios: {', '.join(sorted(obrigatorias))})")
            linhas, endereco = fn(linhas, analisar(linhas), op)
        except _Falha as f:
            raise Invalido(f"Operação {n} ({nome or '?'}): {f.motivo}. Nenhuma operação foi gravada.", f.codigo) from None
        afetadas = [(e, r) for e, r in afetadas if e != endereco] + [(endereco, nome == "remover_secao")]
    novo = _juntar(linhas)
    if texto.endswith("\n") and not novo.endswith("\n"):
        novo += "\n"
    finais = analisar(_linhas(novo))
    tamanhos = {s.endereco: _tamanho(_linhas(novo)[max(s.inicio, 0):s.fim]) for s in finais}
    res = []
    for endereco, removida in afetadas:
        if removida and endereco not in tamanhos:
            res.append({"caminho": endereco, "removida": True})
        else:  # sem tamanho: o endereço mudou numa operação seguinte (ex.: título renomeado)
            res.append({"caminho": endereco, "tamanho": tamanhos.get(endereco)})
    return novo, res
