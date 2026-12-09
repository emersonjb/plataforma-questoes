"""Atividade recente do aluno num edital, para o professor (SPEC §6.12.6, ferramenta `atividade_recente`).

Serve à conversa e a qualquer outro fluxo: o que o aluno respondeu, comentou e escreveu por último,
e o que o professor já disse a ele. Só o edital vinculado (e nada de outros editais do aluno).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Ciclo,
    ComentarioProfessor,
    Conta,
    Correcao,
    PerguntaAberta,
    Questao,
    QuestaoNo,
    RespostaAberta,
    ResumoAluno,
    ResumoProfessor,
    Tentativa,
)
from app.services import assets, controle_tempo, editais, listas, permissoes, questoes
from app.services.erros import Invalido

LIMITE_PADRAO = 20
LIMITE_MAX = 100


def _limite(valor: Any) -> int:
    if valor is None:
        return LIMITE_PADRAO
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise Invalido("limite deve ser inteiro")
    return max(1, min(valor, LIMITE_MAX))


def _comentarios_anteriores(db: Session, edital_id: int, questao_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not questao_ids:
        return {}
    por_questao: dict[int, list[dict[str, Any]]] = {}
    for c in db.scalars(
        select(ComentarioProfessor)
        .join(Correcao, Correcao.id == ComentarioProfessor.correcao_id)
        .join(Ciclo, Ciclo.id == Correcao.ciclo_id)
        .where(Ciclo.edital_id == edital_id, Correcao.status == "publicada", ComentarioProfessor.questao_id.in_(questao_ids))
        .order_by(ComentarioProfessor.id)
    ):
        por_questao.setdefault(c.questao_id, []).append(
            {"ciclo_numero": c.correcao.ciclo.numero, "categoria": c.categoria, "texto_md": c.texto_md}
        )
    return por_questao


def recente(
    db: Session, professor: Conta, edital_id: int, questao_id: int | None = None, no_id: int | None = None, limite: Any = None
) -> dict[str, Any]:
    edital = permissoes.obter_edital(db, professor, edital_id)
    permissoes.exigir_professor_vinculado(professor, edital)
    q = (
        select(Tentativa)
        .join(Questao, Questao.id == Tentativa.questao_id)
        .where(Tentativa.aluno_id == edital.aluno_id, Questao.edital_id == edital.id)
    )
    if questao_id is not None:
        q = q.where(Tentativa.questao_id == questao_id)
    if no_id is not None:
        nos = editais.nos_do_edital(db, edital.id)
        if no_id not in {n.id for n in nos}:
            raise Invalido("Tema não pertence a este edital")
        ids = editais.ids_subarvore(nos, {no_id})
        q = q.where(Tentativa.questao_id.in_(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(ids))))
    tentativas = list(db.scalars(q.order_by(Tentativa.respondida_em.desc(), Tentativa.id.desc()).limit(_limite(limite))))
    anteriores = _comentarios_anteriores(db, edital.id, list({t.questao_id for t in tentativas}))
    origem_lista = listas.origem_das_sessoes(db, {t.sessao_id for t in tentativas if t.sessao.tipo == "fixacao"})
    marcas = controle_tempo.marcas_de_repeticao(db, edital.aluno_id, edital, {t.questao_id for t in tentativas})
    textos: list[str | None] = []
    itens = []
    for t in tentativas:
        textos.extend(questoes.textos_da_questao(t.questao))
        itens.append(
            {
                "tentativa_id": t.id,
                "respondida_em": t.respondida_em,
                "sessao_tipo": t.sessao.tipo,
                "lista": origem_lista.get(t.sessao_id),
                "resposta": t.resposta,
                "resultado": t.resultado,
                "duvidosa": t.duvidosa,
                "nota_discursiva": t.nota_discursiva,
                "conteudo_do_aluno": {"comentario": t.comentario_aluno},
                "questao": questoes.questao_dict(t.questao, True),
                "comentarios_anteriores": anteriores.get(t.questao_id, []),
                **marcas.get(t.id, {}),
                **({"tempo_gasto_s": t.tempo_gasto_s} if edital.controle_tempo else {}),  # §6.14.5
            }
        )
    resultado: dict[str, Any] = {
        "edital": {"id": edital.id, "titulo": edital.titulo},
        "aluno": {"id": edital.aluno_id, "nome_exibicao": edital.aluno.nome_exibicao},
        "tentativas": itens,
    }
    if questao_id is None and no_id is None:
        resultado["resumos_recentes"] = [
            {
                "id": r.id,
                "titulo": r.titulo,
                "no_titulo": r.no.titulo if r.no else None,
                "enviado_em": r.enviado_em,
                "conteudo_do_aluno": {"conteudo_md": r.conteudo_md},
                "nota": r.nota,
                "feedback_md": r.feedback_md,
            }
            for r in db.scalars(
                select(ResumoAluno).where(ResumoAluno.edital_id == edital.id).order_by(ResumoAluno.id.desc()).limit(5)
            )
        ]
        resultado["respostas_abertas_recentes"] = [
            {
                "id": r.id,
                "pergunta": r.pergunta.enunciado_md,
                "respondida_em": r.respondida_em,
                "conteudo_do_aluno": {"conteudo_md": r.conteudo_md},
                "nota": r.nota,
                "feedback_md": r.feedback_md,
            }
            for r in db.scalars(
                select(RespostaAberta)
                .join(PerguntaAberta, PerguntaAberta.id == RespostaAberta.pergunta_id)
                .join(ResumoProfessor, ResumoProfessor.id == PerguntaAberta.resumo_professor_id)
                .where(ResumoProfessor.edital_id == edital.id)
                .order_by(RespostaAberta.id.desc())
                .limit(5)
            )
        ]
        publicadas = list(
            db.scalars(
                select(Correcao)
                .join(Ciclo, Ciclo.id == Correcao.ciclo_id)
                .where(Ciclo.edital_id == edital.id, Correcao.status == "publicada")
                .order_by(Ciclo.numero.desc())
                .limit(3)
            )
        )
        textos.extend(c.mensagem_geral_md for c in publicadas)
        resultado["correcoes_recentes"] = [
            {"id": c.id, "ciclo_numero": c.ciclo.numero, "publicada_em": c.publicada_em, "mensagem_geral_md": c.mensagem_geral_md}
            for c in publicadas
        ]
    resultado["assets"] = assets.referenciados(db, *textos)
    return resultado
