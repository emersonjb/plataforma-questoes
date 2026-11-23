"""Fichas: percepções dos professores sobre o aluno (SPEC §6.10).

Duas formas de escrever: a completa (o texto inteiro, com trava de redução pela API e pelo MCP) e a
parcial, por seções (operações de `secoes_md`, tudo ou nada). Toda escrita guarda antes o texto
substituído em `ficha_versao`, e qualquer versão guardada pode ser restaurada.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conta, FichaEdital, FichaGeral, FichaVersao
from app.services import permissoes, secoes_md
from app.services.erros import Conflito, Invalido, NaoEncontrado
from app.tempo import agora

# Limiar, piso da trava e limite de operações ficam numa função só, em `secoes_md` (§6.10.1, §6.10.3).
passa_da_trava = secoes_md.passa_da_trava
REDUCAO_MAXIMA = secoes_md.REDUCAO_MAXIMA


# --------------------------------------------------------------------------- acesso


@dataclass
class _Alvo:
    """Uma ficha (geral ou do edital), já com a permissão conferida."""

    tipo: str  # geral | edital
    chave: int  # aluno_id ou edital_id
    ficha: FichaGeral | FichaEdital | None

    @property
    def nome_chave(self) -> str:
        return "aluno_id" if self.tipo == "geral" else "edital_id"

    def filtro(self) -> dict[str, Any]:
        return {
            "tipo": self.tipo,
            "aluno_id": self.chave if self.tipo == "geral" else None,
            "edital_id": self.chave if self.tipo == "edital" else None,
        }


def _alvo_geral(db: Session, conta: Conta, aluno_id: int) -> _Alvo:
    aluno = db.get(Conta, aluno_id)
    if aluno is None or aluno.papel != "aluno":
        raise NaoEncontrado("Aluno não encontrado")
    permissoes.exigir_acesso_ficha_geral(db, conta, aluno_id)  # quem lê a ficha geral também escreve
    return _Alvo("geral", aluno_id, db.get(FichaGeral, aluno_id))


def _alvo_edital(db: Session, conta: Conta, edital_id: int, escrita: bool) -> _Alvo:
    edital = permissoes.obter_edital(db, conta, edital_id)
    if escrita:
        permissoes.exigir_professor_vinculado(conta, edital)  # o aluno apenas lê
    else:
        permissoes.exigir_dono_ou_professor(conta, edital)
    return _Alvo("edital", edital_id, db.get(FichaEdital, edital_id))


def _dict(alvo: _Alvo) -> dict[str, Any]:
    f = alvo.ficha
    return {
        alvo.nome_chave: alvo.chave,
        "conteudo_md": f.conteudo_md if f else "",
        "versao": f.versao if f else 0,
        "atualizada_em": f.atualizada_em if f else None,
        "atualizada_por": f.atualizada_por if f else None,
    }


def resumo_da_escrita(ficha: dict[str, Any]) -> dict[str, Any]:
    """Resposta compacta das escritas pelo MCP: sem o texto, com as seções afetadas (§6.10.4)."""
    resumo = {k: v for k, v in ficha.items() if k != "conteudo_md"}
    resumo["tamanho"] = len(ficha["conteudo_md"])
    return resumo


# --------------------------------------------------------------------------- gravação


def _conferir_versao(alvo: _Alvo, versao: Any) -> None:
    if isinstance(versao, bool) or not isinstance(versao, int):
        raise Invalido("Informe a versão lida da ficha")
    atual = alvo.ficha.versao if alvo.ficha else 0
    if atual != versao:
        raise Conflito(
            f"A ficha foi alterada por outra pessoa (versão atual: {atual}). Leia de novo antes de escrever.",
            "conflito_de_versao",
        )


def _gravar(db: Session, alvo: _Alvo, conta: Conta, conteudo_md: str, versao: int, *, trava: bool) -> dict[str, Any]:
    """Concorrência otimista: a escrita envia a versão lida; se a ficha mudou, 409.

    Antes de substituir, guarda o texto atual no histórico (a partir da versão 1: a versão 0 é a
    ficha que ainda não existia).
    """
    if not isinstance(conteudo_md, str):
        raise Invalido("conteudo_md deve ser texto")
    _conferir_versao(alvo, versao)
    ficha = alvo.ficha
    anterior = ficha.conteudo_md if ficha else ""
    if trava and passa_da_trava(len(anterior), len(conteudo_md)):
        raise Invalido(
            f"A escrita deixaria a ficha mais de {round(REDUCAO_MAXIMA * 100)}% menor "
            f"({len(anterior)} → {len(conteudo_md)} caracteres). Para mudar só alguns trechos, use a edição "
            "parcial; para condensar de propósito, envie reducao_intencional=true.",
            "reducao_grande",
        )
    if ficha is None:
        ficha = FichaGeral(aluno_id=alvo.chave) if alvo.tipo == "geral" else FichaEdital(edital_id=alvo.chave)
        ficha.conteudo_md, ficha.versao = "", 0
        db.add(ficha)
        alvo.ficha = ficha
    elif ficha.versao >= 1:
        db.add(
            FichaVersao(
                **alvo.filtro(),
                versao=ficha.versao,
                conteudo_md=ficha.conteudo_md,
                atualizada_em=ficha.atualizada_em,
                atualizada_por=ficha.atualizada_por,
            )
        )
    ficha.conteudo_md = conteudo_md
    ficha.versao = versao + 1
    ficha.atualizada_em = agora()
    ficha.atualizada_por = conta.id
    db.flush()
    return _dict(alvo)


# --------------------------------------------------------------------------- seções e edição parcial (§6.10.2, §6.10.3)


def _texto(alvo: _Alvo) -> str:
    return alvo.ficha.conteudo_md if alvo.ficha else ""


def _secoes(alvo: _Alvo) -> dict[str, Any]:
    texto = _texto(alvo)
    return {alvo.nome_chave: alvo.chave, "versao": alvo.ficha.versao if alvo.ficha else 0, "tamanho": len(texto),
            "secoes": secoes_md.listar(texto)}


def _ler_secoes(alvo: _Alvo, enderecos: Any) -> dict[str, Any]:
    return {alvo.nome_chave: alvo.chave, "versao": alvo.ficha.versao if alvo.ficha else 0,
            "secoes": secoes_md.ler(_texto(alvo), enderecos)}


def _editar(db: Session, alvo: _Alvo, conta: Conta, operacoes: Any, versao: int) -> dict[str, Any]:
    _conferir_versao(alvo, versao)  # conflito antes de qualquer erro de operação
    texto, afetadas = secoes_md.aplicar(_texto(alvo), operacoes)
    return {**_gravar(db, alvo, conta, texto, versao, trava=False), "secoes_afetadas": afetadas}


# --------------------------------------------------------------------------- histórico (§6.10.5)


def _historico(db: Session, alvo: _Alvo) -> dict[str, Any]:
    """Versão atual e versões guardadas, da mais nova para a mais antiga."""
    guardadas = db.scalars(
        select(FichaVersao).filter_by(**alvo.filtro()).order_by(FichaVersao.versao.desc(), FichaVersao.id.desc())
    ).all()
    f = alvo.ficha
    entradas = [(v.versao, v.conteudo_md, v.atualizada_em, v.atualizada_por, False) for v in guardadas]
    if f and f.versao >= 1:
        entradas.insert(0, (f.versao, f.conteudo_md, f.atualizada_em, f.atualizada_por, True))
    ids = {e[3] for e in entradas if e[3] is not None}
    autores = {c.id: c.nome_exibicao for c in db.scalars(select(Conta).where(Conta.id.in_(ids)))} if ids else {}
    itens = [
        {"versao": v, "tamanho": len(texto), "atualizada_em": em, "atualizada_por": por, "autor": autores.get(por),
         "atual": atual}
        for v, texto, em, por, atual in entradas
    ]
    for i, it in enumerate(itens):  # variação em relação à versão imediatamente anterior, quando guardada
        ant = itens[i + 1] if i + 1 < len(itens) and itens[i + 1]["versao"] == it["versao"] - 1 else None
        it["variacao"] = it["tamanho"] - ant["tamanho"] if ant else None
    return {alvo.nome_chave: alvo.chave, "versao_atual": f.versao if f else 0, "versoes": itens}


def _versao(db: Session, alvo: _Alvo, versao: int) -> dict[str, Any]:
    f = alvo.ficha
    if f and versao == f.versao and versao >= 1:
        texto, em, por, atual = f.conteudo_md, f.atualizada_em, f.atualizada_por, True
    else:
        v = db.scalars(
            select(FichaVersao).filter_by(**alvo.filtro(), versao=versao).order_by(FichaVersao.id.desc())
        ).first()
        if v is None:
            raise NaoEncontrado(f"A versão {versao} desta ficha não está no histórico")
        texto, em, por, atual = v.conteudo_md, v.atualizada_em, v.atualizada_por, False
    return {alvo.nome_chave: alvo.chave, "versao": versao, "conteudo_md": texto, "atualizada_em": em,
            "atualizada_por": por, "atual": atual}


def diferenca(antes: str, depois: str) -> list[tuple[str, str]]:
    """Diferença por linha, para a web: (tipo, linha), com tipo em `igual`, `saiu`, `entrou` ou `pulo`."""
    a, b = antes.split("\n"), depois.split("\n")
    res: list[tuple[str, str]] = []
    for grupo in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(2):
        if res:
            res.append(("pulo", "…"))
        for op, i1, i2, j1, j2 in grupo:
            if op == "equal":
                res += [("igual", x) for x in a[i1:i2]]
            else:
                res += [("saiu", x) for x in a[i1:i2]] + [("entrou", x) for x in b[j1:j2]]
    return res


# --------------------------------------------------------------------------- ficha geral


def ler_geral(db: Session, conta: Conta, aluno_id: int) -> dict[str, Any]:
    return _dict(_alvo_geral(db, conta, aluno_id))


def escrever_geral(
    db: Session,
    conta: Conta,
    aluno_id: int,
    conteudo_md: str,
    versao: int,
    *,
    trava: bool = True,
    reducao_intencional: bool = False,
) -> dict[str, Any]:
    """Editável pelo próprio aluno e por qualquer professor vinculado a algum edital dele.

    `trava=False` só para a web, onde a pessoa vê o texto inteiro (§6.10.1).
    """
    alvo = _alvo_geral(db, conta, aluno_id)
    return _gravar(db, alvo, conta, conteudo_md, versao, trava=trava and not reducao_intencional)


def editar_geral(db: Session, conta: Conta, aluno_id: int, operacoes: Any, versao: int) -> dict[str, Any]:
    return _editar(db, _alvo_geral(db, conta, aluno_id), conta, operacoes, versao)


def secoes_geral(db: Session, conta: Conta, aluno_id: int) -> dict[str, Any]:
    return _secoes(_alvo_geral(db, conta, aluno_id))


def ler_secoes_geral(db: Session, conta: Conta, aluno_id: int, enderecos: Any) -> dict[str, Any]:
    return _ler_secoes(_alvo_geral(db, conta, aluno_id), enderecos)


def historico_geral(db: Session, conta: Conta, aluno_id: int) -> dict[str, Any]:
    return _historico(db, _alvo_geral(db, conta, aluno_id))


def versao_geral(db: Session, conta: Conta, aluno_id: int, versao: int) -> dict[str, Any]:
    return _versao(db, _alvo_geral(db, conta, aluno_id), versao)


def restaurar_geral(db: Session, conta: Conta, aluno_id: int, versao: int, versao_lida: int) -> dict[str, Any]:
    """Escrita completa com o texto antigo: versão nova, sem trava (§6.10.4)."""
    alvo = _alvo_geral(db, conta, aluno_id)
    return _gravar(db, alvo, conta, _versao(db, alvo, versao)["conteudo_md"], versao_lida, trava=False)


# --------------------------------------------------------------------------- ficha do edital


def ler_edital(db: Session, conta: Conta, edital_id: int) -> dict[str, Any]:
    return _dict(_alvo_edital(db, conta, edital_id, escrita=False))


def escrever_edital(
    db: Session,
    conta: Conta,
    edital_id: int,
    conteudo_md: str,
    versao: int,
    *,
    trava: bool = True,
    reducao_intencional: bool = False,
) -> dict[str, Any]:
    """Só o professor vinculado escreve; o aluno apenas lê."""
    alvo = _alvo_edital(db, conta, edital_id, escrita=True)
    return _gravar(db, alvo, conta, conteudo_md, versao, trava=trava and not reducao_intencional)


def editar_edital(db: Session, conta: Conta, edital_id: int, operacoes: Any, versao: int) -> dict[str, Any]:
    return _editar(db, _alvo_edital(db, conta, edital_id, escrita=True), conta, operacoes, versao)


def secoes_edital(db: Session, conta: Conta, edital_id: int) -> dict[str, Any]:
    return _secoes(_alvo_edital(db, conta, edital_id, escrita=False))


def ler_secoes_edital(db: Session, conta: Conta, edital_id: int, enderecos: Any) -> dict[str, Any]:
    return _ler_secoes(_alvo_edital(db, conta, edital_id, escrita=False), enderecos)


def historico_edital(db: Session, conta: Conta, edital_id: int) -> dict[str, Any]:
    return _historico(db, _alvo_edital(db, conta, edital_id, escrita=False))


def versao_edital(db: Session, conta: Conta, edital_id: int, versao: int) -> dict[str, Any]:
    return _versao(db, _alvo_edital(db, conta, edital_id, escrita=False), versao)


def restaurar_edital(db: Session, conta: Conta, edital_id: int, versao: int, versao_lida: int) -> dict[str, Any]:
    alvo = _alvo_edital(db, conta, edital_id, escrita=True)
    return _gravar(db, alvo, conta, _versao(db, alvo, versao)["conteudo_md"], versao_lida, trava=False)
