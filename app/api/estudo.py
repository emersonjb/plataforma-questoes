"""REST: sessões de estudo, fila de revisão e recursos."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.api.comum import Aluno, ContaAtual, Db, Professor, novo_router
from app.services import permissoes, recursos, revisao, sessoes, simulado
from app.services.erros import Invalido

router = novo_router()


class SessaoIn(BaseModel):
    edital_id: int
    tipo: Literal["aberta", "erros", "simulado"] = "aberta"
    nos: list[int] | None = None
    quantidade: int | None = None
    toda_a_fila: bool = False


def _estado(db, sessao) -> dict:
    if sessao.tipo == "simulado":
        return simulado.sessao_dict(db, sessao)
    return sessoes.sessao_dict(db, sessao)


@router.post("/sessoes", status_code=201, tags=["Estudo"], summary="Inicia sessão aberta, de erros ou simulado")
def criar(dados: SessaoIn, aluno: Aluno, db: Db) -> dict:
    if dados.tipo == "aberta":
        sessao = sessoes.criar_aberta(db, aluno, dados.edital_id, nos=dados.nos, quantidade=dados.quantidade)
    elif dados.tipo == "erros":
        sessao = sessoes.criar_erros(
            db, aluno, dados.edital_id, nos=dados.nos, toda_a_fila=dados.toda_a_fila, quantidade=dados.quantidade
        )
    else:
        sessao = simulado.criar(db, aluno, dados.edital_id)
    return _estado(db, sessao)


@router.get("/sessoes", tags=["Estudo"])
def listar(aluno: Aluno, db: Db, edital_id: int | None = None, tipo: str | None = None) -> dict:
    itens = sessoes.listar(db, aluno, edital_id, tipo)
    return {
        "itens": [
            simulado.sessao_dict(db, s, detalhada=False) if s.tipo == "simulado" else sessoes.sessao_dict(db, s, detalhada=False)
            for s in itens
        ]
    }


@router.get("/sessoes/{sessao_id}", tags=["Estudo"], summary="Estado da sessão (gabarito só do que já foi respondido)")
def ver(sessao_id: int, conta: ContaAtual, db: Db) -> dict:
    return _estado(db, sessoes.obter(db, conta, sessao_id))


class RespostaIn(BaseModel):
    questao_id: int
    resposta: str | None = None
    duvidosa: bool = False
    comentario: str | None = None
    tempo_gasto_s: int | None = Field(
        None, description="Segundos na questão. Simulado: tempo desde o último envio, somado ao da questão (§6.14.2)"
    )


@router.post(
    "/sessoes/{sessao_id}/respostas",
    tags=["Estudo"],
    summary="Responde uma questão (aberta/erros: gabarito imediato; simulado: salva rascunho)",
)
def responder(sessao_id: int, dados: RespostaIn, aluno: Aluno, db: Db) -> dict[str, Any]:
    sessao = sessoes.obter(db, aluno, sessao_id)
    if sessao.tipo == "simulado":
        return simulado.salvar_rascunho(
            db, aluno, sessao_id, dados.questao_id, resposta=dados.resposta, duvidosa=dados.duvidosa, comentario=dados.comentario,
            tempo_s=dados.tempo_gasto_s,  # no simulado, somado ao tempo da questão (§6.14.2)
        )  # fmt: skip
    tentativa = sessoes.responder(
        db,
        aluno,
        sessao_id,
        dados.questao_id,
        dados.resposta,
        duvidosa=dados.duvidosa,
        comentario=dados.comentario,
        tempo_gasto_s=dados.tempo_gasto_s,
    )
    return sessoes.tentativa_dict(tentativa)


class ContinuarIn(BaseModel):
    quantidade: int | None = None


@router.post("/sessoes/{sessao_id}/continuar", tags=["Estudo"], summary="Acrescenta um novo lote à sessão")
def continuar(sessao_id: int, dados: ContinuarIn, aluno: Aluno, db: Db) -> dict:
    r = sessoes.continuar(db, aluno, sessao_id, dados.quantidade)
    return {**r, "sessao": _estado(db, sessoes.obter(db, aluno, sessao_id))}


@router.post("/sessoes/{sessao_id}/encerrar", tags=["Estudo"], summary="Encerra a sessão (no simulado: envio final)")
def encerrar(sessao_id: int, aluno: Aluno, db: Db) -> dict:
    sessao = sessoes.obter(db, aluno, sessao_id)
    if sessao.tipo == "simulado":
        return simulado.sessao_dict(db, simulado.enviar(db, aluno, sessao_id))
    return sessoes.sessao_dict(db, sessoes.encerrar(db, aluno, sessao_id))


@router.get("/editais/{edital_id}/revisoes", tags=["Estudo"], summary="Fila de revisão (FSRS) do aluno no edital")
def revisoes(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    cartoes = revisao.cartoes_do_edital(db, edital.aluno_id, edital.id)
    return {
        **revisao.fila(db, edital.aluno_id, edital),
        "cartoes": [{"questao_id": c.questao_id, "proxima_em": c.proxima_em} for c in cartoes],
    }


# --------------------------------------------------------------------------- recursos


class RecursoIn(BaseModel):
    questao_id: int
    texto_md: str
    sessao_id: int | None = None


@router.post("/recursos", status_code=201, tags=["Recursos"])
def abrir_recurso(dados: RecursoIn, aluno: Aluno, db: Db) -> dict:
    return recursos.recurso_dict(recursos.abrir(db, aluno, dados.questao_id, dados.texto_md, dados.sessao_id))


@router.get("/recursos", tags=["Recursos"], summary="Recursos do aluno, ou dos editais vinculados ao professor")
def listar_recursos(conta: ContaAtual, db: Db, edital_id: int | None = None, status: str | None = None) -> dict:
    itens = recursos.listar(db, conta, edital_id=edital_id, status=status)
    return {"itens": [recursos.recurso_dict(r, db) for r in itens]}


class RespostaRecursoIn(BaseModel):
    decisao: Literal["deferido_gabarito", "deferido_anulacao", "indeferido"]
    resposta_md: str
    novo_gabarito: str | None = None


@router.post("/recursos/{recurso_id}/responder", tags=["Recursos"])
def responder_recurso(recurso_id: int, dados: RespostaRecursoIn, professor: Professor, db: Db) -> dict:
    r = recursos.responder(db, professor, recurso_id, dados.decisao, dados.resposta_md, novo_gabarito=dados.novo_gabarito)
    return recursos.recurso_dict(r, db)
