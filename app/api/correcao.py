"""REST: resumos, perguntas abertas, ciclos/correção, fichas e estatísticas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.api.comum import Aluno, ContaAtual, Db, Professor, novo_router
from app.services import ciclos, correcao, estatisticas, fichas, permissoes, resumos

router = novo_router()

# --------------------------------------------------------------------------- resumos


class ResumoIn(BaseModel):
    edital_id: int
    no_id: int
    titulo: str
    conteudo_md: str


class ResumoPatch(BaseModel):
    titulo: str | None = None
    conteudo_md: str | None = None


@router.post("/resumos", status_code=201, tags=["Resumos"])
def enviar_resumo(dados: ResumoIn, aluno: Aluno, db: Db) -> dict:
    r = resumos.enviar(db, aluno, dados.edital_id, dados.no_id, dados.titulo, dados.conteudo_md)
    return resumos.resumo_dict(db, aluno, r)


@router.get("/resumos", tags=["Resumos"], summary="Resumos do aluno (o professor informa o edital)")
def listar_resumos(conta: ContaAtual, db: Db, edital_id: int | None = None) -> dict:
    return {"itens": [resumos.resumo_dict(db, conta, r) for r in resumos.listar(db, conta, edital_id)]}


@router.patch("/resumos/{resumo_id}", tags=["Resumos"], summary="Edita o resumo (até ser corrigido)")
def editar_resumo(resumo_id: int, dados: ResumoPatch, aluno: Aluno, db: Db) -> dict:
    r = resumos.editar(db, aluno, resumo_id, titulo=dados.titulo, conteudo_md=dados.conteudo_md)
    return resumos.resumo_dict(db, aluno, r)


@router.get("/resumos-professor", tags=["Resumos"], summary="Resumos do professor publicados, com perguntas abertas")
def resumos_professor(conta: ContaAtual, db: Db, edital_id: int | None = None) -> dict:
    return {"itens": [resumos.resumo_professor_dict(db, conta, r) for r in resumos.resumos_do_professor(db, conta, edital_id)]}


class RespostaAbertaIn(BaseModel):
    pergunta_id: int
    conteudo_md: str


@router.post("/respostas-abertas", tags=["Resumos"], summary="Responde (ou edita, até o fim do ciclo) uma pergunta aberta")
def responder_pergunta(dados: RespostaAbertaIn, aluno: Aluno, db: Db) -> dict:
    r = resumos.responder_pergunta(db, aluno, dados.pergunta_id, dados.conteudo_md)
    return resumos.resposta_dict(db, aluno, r)


# --------------------------------------------------------------------------- ciclos e correção


@router.get("/pendencias", tags=["Ciclos e correção"], summary="Pendências do professor (ou do aluno)")
def pendencias(conta: ContaAtual, db: Db) -> dict:
    if conta.papel == "professor":
        return correcao.pendencias(db, conta)
    permissoes.exigir_leitor(conta)
    return correcao.pendencias_do_aluno(db, conta)


@router.get("/editais/{edital_id}/ciclos", tags=["Ciclos e correção"])
def listar_ciclos(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    return {"itens": [ciclos.ciclo_dict(c) for c in ciclos.listar(db, edital)]}


@router.get("/ciclos/{ciclo_id}/pacote", tags=["Ciclos e correção"], summary="Tudo o que o professor precisa para corrigir o ciclo")
def pacote(ciclo_id: int, professor: Professor, db: Db, acertos_convictos_completos: bool = False) -> dict:
    """Acertos convictos sem comentário do aluno vêm resumidos, salvo com `acertos_convictos_completos=true`."""
    return correcao.pacote(db, professor, ciclo_id, acertos_convictos_completos)


class CorrecaoIn(BaseModel):
    mensagem_geral_md: str | None = None


@router.post("/ciclos/{ciclo_id}/correcao", tags=["Ciclos e correção"], summary="Inicia (ou retoma) a correção em elaboração")
def iniciar(ciclo_id: int, dados: CorrecaoIn, professor: Professor, db: Db) -> dict:
    return correcao.correcao_dict(db, professor, correcao.iniciar(db, professor, ciclo_id, dados.mensagem_geral_md))


class ComentarioIn(BaseModel):
    tentativa_id: int
    texto_md: str
    ordem: int | None = None


class ComentariosIn(BaseModel):
    comentarios: list[ComentarioIn]


@router.post("/correcoes/{correcao_id}/comentarios", tags=["Ciclos e correção"], summary="Comentários em lote")
def comentarios(correcao_id: int, dados: ComentariosIn, professor: Professor, db: Db) -> dict:
    salvos = correcao.adicionar_comentarios(
        db, professor, correcao_id, [c.model_dump(exclude_none=True) for c in dados.comentarios]
    )
    return {"salvos": len(salvos)}


class AvaliacaoIn(BaseModel):
    tipo: Literal["resumo", "resposta_aberta", "discursiva"]
    id: int = Field(description="Id do resumo, da resposta aberta ou da tentativa discursiva")
    nota: float
    feedback_md: str | None = None


class AvaliacoesIn(BaseModel):
    avaliacoes: list[AvaliacaoIn]


@router.post("/correcoes/{correcao_id}/avaliacoes", tags=["Ciclos e correção"], summary="Notas 0–100 em lote")
def avaliacoes(correcao_id: int, dados: AvaliacoesIn, professor: Professor, db: Db) -> dict:
    return correcao.avaliar(db, professor, correcao_id, [a.model_dump() for a in dados.avaliacoes])


class ResumoProfessorIn(BaseModel):
    titulo: str
    conteudo_md: str
    perguntas: list[str] = []
    no_id: int | None = None


@router.post("/correcoes/{correcao_id}/resumos-professor", status_code=201, tags=["Ciclos e correção"])
def resumo_professor(correcao_id: int, dados: ResumoProfessorIn, professor: Professor, db: Db) -> dict:
    rp = correcao.adicionar_resumo_professor(db, professor, correcao_id, **dados.model_dump())
    return resumos.resumo_professor_dict(db, professor, rp)


@router.post("/correcoes/{correcao_id}/publicar", tags=["Ciclos e correção"])
def publicar(correcao_id: int, dados: CorrecaoIn, professor: Professor, db: Db) -> dict:
    return correcao.correcao_dict(db, professor, correcao.publicar(db, professor, correcao_id, dados.mensagem_geral_md))


@router.get("/correcoes", tags=["Ciclos e correção"], summary="Correções publicadas (aluno) ou dos editais vinculados (professor)")
def listar_correcoes(conta: ContaAtual, db: Db, edital_id: int | None = None) -> dict:
    return {"itens": [correcao.correcao_dict(db, conta, c, detalhada=False) for c in correcao.listar(db, conta, edital_id)]}


@router.get("/correcoes/{correcao_id}", tags=["Ciclos e correção"])
def ver_correcao(correcao_id: int, conta: ContaAtual, db: Db) -> dict:
    return correcao.correcao_dict(db, conta, correcao.obter(db, conta, correcao_id, marcar_lida=True))


# --------------------------------------------------------------------------- fichas


class FichaIn(BaseModel):
    conteudo_md: str
    versao: int = Field(description="Versão lida; se a ficha mudou desde então, a escrita devolve 409")


@router.get("/alunos/{aluno_id}/ficha", tags=["Fichas"])
def ler_ficha_geral(aluno_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.ler_geral(db, conta, aluno_id)


@router.put("/alunos/{aluno_id}/ficha", tags=["Fichas"])
def escrever_ficha_geral(aluno_id: int, dados: FichaIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.escrever_geral(db, conta, aluno_id, dados.conteudo_md, dados.versao)


@router.get("/editais/{edital_id}/ficha", tags=["Fichas"])
def ler_ficha_edital(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.ler_edital(db, conta, edital_id)


@router.put("/editais/{edital_id}/ficha", tags=["Fichas"])
def escrever_ficha_edital(edital_id: int, dados: FichaIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.escrever_edital(db, conta, edital_id, dados.conteudo_md, dados.versao)


# --------------------------------------------------------------------------- estatísticas


@router.get("/editais/{edital_id}/estatisticas", tags=["Estatísticas"], summary="Estatísticas do aluno no edital")
def ver_estatisticas(
    edital_id: int, conta: ContaAtual, db: Db, inicio: datetime | None = None, fim: datetime | None = None
) -> dict[str, Any]:
    return estatisticas.do_edital(db, conta, edital_id, inicio, fim)
