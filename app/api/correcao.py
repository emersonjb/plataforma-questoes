"""REST: resumos, perguntas abertas, ciclos/correção, fichas e estatísticas."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import Query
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
    reducao_intencional: bool = Field(
        False, description="Permite condensar: sem isso, a escrita que encolhe a ficha mais de 20% é recusada (422)"
    )


class OperacaoFicha(BaseModel):
    """Uma operação da edição parcial (SPEC §6.10.3); só os campos da operação escolhida."""

    model_config = {"extra": "forbid"}
    substituir_secao: str | None = Field(None, description="Endereço da seção cujo conteúdo será trocado por `texto`")
    nova_secao: str | None = Field(None, description="Título da seção nova (sem #), com `texto`, `dentro_de?`, `depois_de?`")
    acrescentar: str | None = Field(None, description="Texto acrescentado ao fim do texto próprio de `secao` (ou da ficha)")
    remover_secao: str | None = Field(None, description="Endereço da seção a remover, com as subseções")
    trocar: str | None = Field(None, description="Trecho literal único (na `secao`, ou na ficha toda), trocado por `por`")
    texto: str | None = None
    por: str | None = None
    secao: str | None = Field(None, description="Endereço: caminho de títulos separados por ' > ', ou só o final")
    dentro_de: str | None = None
    depois_de: str | None = None
    reducao_intencional: bool | None = None


class FichaPatch(BaseModel):
    versao: int = Field(description="Versão lida; se a ficha mudou desde então, a escrita devolve 409")
    operacoes: list[OperacaoFicha] = Field(description="Aplicadas em ordem; se uma falha, nenhuma é gravada")


class RestaurarIn(BaseModel):
    versao_lida: int = Field(description="Versão atual lida; se a ficha mudou desde então, 409")


def _operacoes(dados: FichaPatch) -> list[dict]:
    return [o.model_dump(exclude_none=True) for o in dados.operacoes]


@router.get("/alunos/{aluno_id}/ficha", tags=["Fichas"])
def ler_ficha_geral(aluno_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.ler_geral(db, conta, aluno_id)


@router.put("/alunos/{aluno_id}/ficha", tags=["Fichas"])
def escrever_ficha_geral(aluno_id: int, dados: FichaIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.escrever_geral(
        db, conta, aluno_id, dados.conteudo_md, dados.versao, reducao_intencional=dados.reducao_intencional
    )


@router.patch("/alunos/{aluno_id}/ficha", tags=["Fichas"], summary="Edição parcial da ficha geral")
def editar_ficha_geral(aluno_id: int, dados: FichaPatch, conta: ContaAtual, db: Db) -> dict:
    return fichas.editar_geral(db, conta, aluno_id, _operacoes(dados), dados.versao)


@router.get("/alunos/{aluno_id}/ficha/secoes", tags=["Fichas"], summary="Árvore de seções da ficha geral")
def secoes_ficha_geral(aluno_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.secoes_geral(db, conta, aluno_id)


@router.get("/alunos/{aluno_id}/ficha/secao", tags=["Fichas"], summary="Texto de seções da ficha geral")
def secao_ficha_geral(aluno_id: int, conta: ContaAtual, db: Db, caminho: Annotated[list[str], Query()]) -> dict:
    return fichas.ler_secoes_geral(db, conta, aluno_id, caminho)


@router.get("/alunos/{aluno_id}/ficha/versoes", tags=["Fichas"], summary="Histórico da ficha geral")
def historico_ficha_geral(aluno_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.historico_geral(db, conta, aluno_id)


@router.get("/alunos/{aluno_id}/ficha/versoes/{versao}", tags=["Fichas"])
def versao_ficha_geral(aluno_id: int, versao: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.versao_geral(db, conta, aluno_id, versao)


@router.post("/alunos/{aluno_id}/ficha/versoes/{versao}/restaurar", tags=["Fichas"])
def restaurar_ficha_geral(aluno_id: int, versao: int, dados: RestaurarIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.restaurar_geral(db, conta, aluno_id, versao, dados.versao_lida)


@router.get("/editais/{edital_id}/ficha", tags=["Fichas"])
def ler_ficha_edital(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.ler_edital(db, conta, edital_id)


@router.put("/editais/{edital_id}/ficha", tags=["Fichas"])
def escrever_ficha_edital(edital_id: int, dados: FichaIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.escrever_edital(
        db, conta, edital_id, dados.conteudo_md, dados.versao, reducao_intencional=dados.reducao_intencional
    )


@router.patch("/editais/{edital_id}/ficha", tags=["Fichas"], summary="Edição parcial da ficha do edital")
def editar_ficha_edital(edital_id: int, dados: FichaPatch, conta: ContaAtual, db: Db) -> dict:
    return fichas.editar_edital(db, conta, edital_id, _operacoes(dados), dados.versao)


@router.get("/editais/{edital_id}/ficha/secoes", tags=["Fichas"], summary="Árvore de seções da ficha do edital")
def secoes_ficha_edital(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.secoes_edital(db, conta, edital_id)


@router.get("/editais/{edital_id}/ficha/secao", tags=["Fichas"], summary="Texto de seções da ficha do edital")
def secao_ficha_edital(edital_id: int, conta: ContaAtual, db: Db, caminho: Annotated[list[str], Query()]) -> dict:
    return fichas.ler_secoes_edital(db, conta, edital_id, caminho)


@router.get("/editais/{edital_id}/ficha/versoes", tags=["Fichas"], summary="Histórico da ficha do edital")
def historico_ficha_edital(edital_id: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.historico_edital(db, conta, edital_id)


@router.get("/editais/{edital_id}/ficha/versoes/{versao}", tags=["Fichas"])
def versao_ficha_edital(edital_id: int, versao: int, conta: ContaAtual, db: Db) -> dict:
    return fichas.versao_edital(db, conta, edital_id, versao)


@router.post("/editais/{edital_id}/ficha/versoes/{versao}/restaurar", tags=["Fichas"])
def restaurar_ficha_edital(edital_id: int, versao: int, dados: RestaurarIn, conta: ContaAtual, db: Db) -> dict:
    return fichas.restaurar_edital(db, conta, edital_id, versao, dados.versao_lida)


# --------------------------------------------------------------------------- estatísticas


@router.get("/editais/{edital_id}/estatisticas", tags=["Estatísticas"], summary="Estatísticas do aluno no edital")
def ver_estatisticas(
    edital_id: int,
    conta: ContaAtual,
    db: Db,
    inicio: datetime | None = None,
    fim: datetime | None = None,
    tentativas: Literal["novas", "revisao"] | None = Query(
        None, description="Só primeiras tentativas de cada questão (novas) ou só as seguintes (revisao); ausente = todas"
    ),
) -> dict[str, Any]:
    return estatisticas.do_edital(db, conta, edital_id, inicio, fim, tentativas or "")
