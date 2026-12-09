"""Editais: criação, configuração, árvore de temas e cópia (SPEC §6.1)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.db.models import (
    Conta,
    Edital,
    NoEdital,
    Questao,
    QuestaoNo,
    ResumoAluno,
    ResumoProfessor,
    SessaoQuestao,
    TextoBase,
)
from app.services import controle_tempo, permissoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.services.paginacao import paginar

TIPOS_QUESTAO = ("multipla_escolha", "certo_errado", "discursiva")

PADRAO_REGRAS_SIMULADO: dict[str, Any] = {
    "duracao_min": 240,
    "total_questoes": 120,
    "pontuacao": {"acerto": 1, "erro": 0, "branco": 0},
    "permitir_branco": True,
    "anulada_pontua": True,
    "nota_corte": None,  # em pontos, na mesma escala da pontuação
    "usar_peso_pontuacao_dos_nos": True,
    "tipos": ["multipla_escolha", "certo_errado"],
}

CICLO_INTERVALO_PADRAO = 7


# --------------------------------------------------------------------------- validação


def _numero(valor: Any, nome: str, minimo: float | None = None, inteiro: bool = False) -> Any:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise Invalido(f"{nome} deve ser numérico")
    if inteiro and int(valor) != valor:
        raise Invalido(f"{nome} deve ser inteiro")
    if minimo is not None and valor < minimo:
        raise Invalido(f"{nome} deve ser no mínimo {minimo}")
    return int(valor) if inteiro else valor


def normalizar_regras_simulado(regras: dict[str, Any] | None) -> dict[str, Any]:
    """Completa com os padrões e valida. Chaves desconhecidas são rejeitadas."""
    regras = dict(regras or {})
    desconhecidas = set(regras) - set(PADRAO_REGRAS_SIMULADO)
    if desconhecidas:
        raise Invalido(f"Regras de simulado desconhecidas: {', '.join(sorted(desconhecidas))}")
    r = {**PADRAO_REGRAS_SIMULADO, **regras}
    r["duracao_min"] = _numero(r["duracao_min"], "duracao_min", 1, inteiro=True)
    r["total_questoes"] = _numero(r["total_questoes"], "total_questoes", 1, inteiro=True)
    pont = {**PADRAO_REGRAS_SIMULADO["pontuacao"], **(r["pontuacao"] or {})}
    if set(pont) != {"acerto", "erro", "branco"}:
        raise Invalido("pontuacao aceita apenas acerto, erro e branco")
    r["pontuacao"] = {k: _numero(v, f"pontuacao.{k}") for k, v in pont.items()}
    for chave in ("permitir_branco", "anulada_pontua", "usar_peso_pontuacao_dos_nos"):
        if not isinstance(r[chave], bool):
            raise Invalido(f"{chave} deve ser verdadeiro ou falso")
    if r["nota_corte"] is not None:
        r["nota_corte"] = _numero(r["nota_corte"], "nota_corte")
    tipos = r["tipos"]
    if not isinstance(tipos, list) or not tipos or any(t not in TIPOS_QUESTAO for t in tipos):
        raise Invalido(f"tipos deve ser uma lista não vazia entre: {', '.join(TIPOS_QUESTAO)}")
    r["tipos"] = list(dict.fromkeys(tipos))
    return r


def _validar_config(campos: dict[str, Any]) -> None:
    if "ciclo_intervalo_dias" in campos:
        campos["ciclo_intervalo_dias"] = _numero(campos["ciclo_intervalo_dias"], "ciclo_intervalo_dias", 1, inteiro=True)
        if campos["ciclo_intervalo_dias"] > 365:
            raise Invalido("ciclo_intervalo_dias deve ser no máximo 365")
    if "pct_revisao_em_sessao" in campos:
        v = _numero(campos["pct_revisao_em_sessao"], "pct_revisao_em_sessao", 0, inteiro=True)
        if v > 100:
            raise Invalido("pct_revisao_em_sessao deve estar entre 0 e 100")
        campos["pct_revisao_em_sessao"] = v
    if "limiar_acerto_discursiva" in campos:
        v = _numero(campos["limiar_acerto_discursiva"], "limiar_acerto_discursiva", 0, inteiro=True)
        if v > 100:
            raise Invalido("limiar_acerto_discursiva deve estar entre 0 e 100")
        campos["limiar_acerto_discursiva"] = v
    if "regras_simulado" in campos:
        campos["regras_simulado"] = normalizar_regras_simulado(campos["regras_simulado"])
    if "controle_tempo" in campos:
        if not isinstance(campos["controle_tempo"], bool):
            raise Invalido("controle_tempo deve ser verdadeiro ou falso")
    if "tempo_alvo_s" in campos and campos["tempo_alvo_s"] is not None:
        v = _numero(campos["tempo_alvo_s"], "tempo_alvo_s", 1, inteiro=True)
        if v > 3600:
            raise Invalido("tempo_alvo_s deve ser no máximo 3600 (1 hora por questão)")
        campos["tempo_alvo_s"] = v
    if "formato_prova" in campos and not isinstance(campos["formato_prova"], dict):
        raise Invalido("formato_prova deve ser um objeto")
    if "ano" in campos and campos["ano"] is not None:
        campos["ano"] = _numero(campos["ano"], "ano", 1900, inteiro=True)
    if "titulo" in campos:
        campos["titulo"] = str(campos["titulo"] or "").strip()
        if not campos["titulo"]:
            raise Invalido("Informe o título do edital")


_CAMPOS_NO = ("codigo", "titulo", "descricao_md", "qtd_questoes_prova", "peso_pontuacao", "excluido")


def _campos_no(dados: dict[str, Any], parcial: bool = False) -> dict[str, Any]:
    campos = {k: dados[k] for k in _CAMPOS_NO if k in dados}
    if "titulo" in campos or not parcial:
        campos["titulo"] = str(campos.get("titulo") or "").strip()
        if not campos["titulo"]:
            raise Invalido("Todo tema precisa de título")
    if campos.get("codigo") is not None:
        campos["codigo"] = str(campos["codigo"]).strip()[:64] or None
    if "descricao_md" in campos:
        campos["descricao_md"] = campos["descricao_md"] or ""
    for chave in ("qtd_questoes_prova", "peso_pontuacao"):
        if campos.get(chave) is not None:
            campos[chave] = float(_numero(campos[chave], chave, 0))
    if "excluido" in campos:
        campos["excluido"] = bool(campos["excluido"])
    return campos


# --------------------------------------------------------------------------- serialização


def edital_dict(e: Edital, detalhado: bool = False) -> dict[str, Any]:
    d = {
        "id": e.id,
        "titulo": e.titulo,
        "orgao": e.orgao,
        "cargo": e.cargo,
        "banca": e.banca,
        "ano": e.ano,
        "aluno": {"id": e.aluno_id, "nome_exibicao": e.aluno.nome_exibicao, "login": e.aluno.login},
        "professor": (
            {"id": e.professor_id, "nome_exibicao": e.professor.nome_exibicao, "login": e.professor.login}
            if e.professor is not None
            else None
        ),
        "arquivado": e.arquivado,
        "copiado_de_edital_id": e.copiado_de_edital_id,
        "criado_em": e.criado_em,
    }
    if detalhado:
        d.update(
            descricao_md=e.descricao_md,
            texto_original_md=e.texto_original_md,
            observacoes_aluno_md=e.observacoes_aluno_md,
            formato_prova=e.formato_prova,
            ciclo_intervalo_dias=e.ciclo_intervalo_dias,
            pct_revisao_em_sessao=e.pct_revisao_em_sessao,
            limiar_acerto_discursiva=e.limiar_acerto_discursiva,
            regras_simulado=normalizar_regras_simulado(e.regras_simulado),
            controle_tempo=e.controle_tempo,
            tempo_alvo_s=e.tempo_alvo_s,
            tempo_alvo_efetivo_s=controle_tempo.alvo_efetivo(e),
        )
    return d


def nos_do_edital(db: Session, edital_id: int) -> list[NoEdital]:
    return list(
        db.scalars(select(NoEdital).where(NoEdital.edital_id == edital_id).order_by(NoEdital.ordem, NoEdital.id))
    )


def mapa_filhos(nos: list[NoEdital]) -> dict[int | None, list[NoEdital]]:
    filhos: dict[int | None, list[NoEdital]] = defaultdict(list)
    for no in nos:
        filhos[no.pai_id].append(no)
    return filhos


def ids_subarvore(nos: list[NoEdital], raizes: list[int] | set[int]) -> set[int]:
    """Ids dos nós `raizes` e de todos os seus descendentes."""
    filhos = mapa_filhos(nos)
    resultado: set[int] = set()
    pilha = list(raizes)
    while pilha:
        atual = pilha.pop()
        if atual in resultado:
            continue
        resultado.add(atual)
        pilha.extend(f.id for f in filhos.get(atual, []))
    return resultado


def ids_efetivamente_excluidos(nos: list[NoEdital]) -> set[int]:
    """Nós marcados `excluido` e seus descendentes (a exclusão vale para a subárvore)."""
    return ids_subarvore(nos, [n.id for n in nos if n.excluido])


def caminho_do_no(nos_por_id: dict[int, NoEdital], no_id: int) -> str:
    partes: list[str] = []
    atual = nos_por_id.get(no_id)
    while atual is not None:
        partes.append(atual.titulo)
        atual = nos_por_id.get(atual.pai_id) if atual.pai_id else None
    return " › ".join(reversed(partes))


def contagem_questoes_por_no(db: Session, edital_id: int) -> dict[int, int]:
    linhas = db.execute(
        select(QuestaoNo.no_id, func.count())
        .join(Questao, Questao.id == QuestaoNo.questao_id)
        .where(Questao.edital_id == edital_id)
        .group_by(QuestaoNo.no_id)
    )
    return dict(linhas.all())


def no_dict(no: NoEdital) -> dict[str, Any]:
    return {
        "id": no.id,
        "pai_id": no.pai_id,
        "codigo": no.codigo,
        "titulo": no.titulo,
        "descricao_md": no.descricao_md,
        "ordem": no.ordem,
        "qtd_questoes_prova": no.qtd_questoes_prova,
        "peso_pontuacao": no.peso_pontuacao,
        "excluido": no.excluido,
    }


def arvore(db: Session, edital: Edital, com_contagem: bool = True) -> list[dict[str, Any]]:
    """Árvore aninhada. `questoes` = classificadas diretamente; `questoes_subarvore` = distintas na subárvore."""
    nos = nos_do_edital(db, edital.id)
    filhos = mapa_filhos(nos)
    diretas = contagem_questoes_por_no(db, edital.id) if com_contagem else {}
    por_no: dict[int, set[int]] = defaultdict(set)
    if com_contagem:
        for qid, nid in db.execute(
            select(QuestaoNo.questao_id, QuestaoNo.no_id)
            .join(Questao, Questao.id == QuestaoNo.questao_id)
            .where(Questao.edital_id == edital.id)
        ):
            por_no[nid].add(qid)

    def montar(pai_id: int | None) -> tuple[list[dict[str, Any]], set[int]]:
        itens, todas = [], set()
        for no in filhos.get(pai_id, []):
            sub, qs = montar(no.id)
            qs |= por_no.get(no.id, set())
            d = no_dict(no)
            if com_contagem:
                d["questoes"] = diretas.get(no.id, 0)
                d["questoes_subarvore"] = len(qs)
            d["filhos"] = sub
            itens.append(d)
            todas |= qs
        return itens, todas

    return montar(None)[0]


# --------------------------------------------------------------------------- consultas


def listar(
    db: Session,
    conta: Conta,
    *,
    aluno_id: int | None = None,
    professor_id: int | None = None,
    busca: str | None = None,
    incluir_arquivados: bool = False,
    cursor: str | None = None,
    limite: int | None = None,
) -> tuple[list[Edital], str | None]:
    permissoes.exigir_leitor(conta)
    q = select(Edital)
    if aluno_id is not None:
        q = q.where(Edital.aluno_id == aluno_id)
    if professor_id is not None:
        q = q.where(Edital.professor_id == professor_id)
    if not incluir_arquivados:
        q = q.where(Edital.arquivado.is_(False))
    if busca and busca.strip():
        termo = f"%{busca.strip()}%"
        q = q.where(
            or_(Edital.titulo.ilike(termo), Edital.orgao.ilike(termo), Edital.cargo.ilike(termo), Edital.banca.ilike(termo))
        )
    return paginar(db, q, Edital.id, cursor, limite, decrescente=True)


def obter(db: Session, conta: Conta, edital_id: int) -> Edital:
    return permissoes.obter_edital(db, conta, edital_id)


# --------------------------------------------------------------------------- criação e configuração

_CAMPOS_EDITAL = (
    "titulo",
    "orgao",
    "cargo",
    "banca",
    "ano",
    "descricao_md",
    "texto_original_md",
    "observacoes_aluno_md",
    "formato_prova",
    "ciclo_intervalo_dias",
    "pct_revisao_em_sessao",
    "limiar_acerto_discursiva",
    "regras_simulado",
    "controle_tempo",
    "tempo_alvo_s",
)


def criar(db: Session, aluno: Conta, dados: dict[str, Any]) -> Edital:
    if aluno.papel != "aluno":
        raise SemPermissao("Apenas alunos criam editais")
    dados = dict(dados)
    arvore_in = dados.pop("arvore", None) or []
    campos = {k: v for k, v in dados.items() if k in _CAMPOS_EDITAL and v is not None}
    campos.setdefault("titulo", "")
    campos.setdefault("regras_simulado", {})
    _validar_config(campos)
    edital = Edital(aluno_id=aluno.id, **campos)
    db.add(edital)
    db.flush()
    _criar_subarvore(db, edital.id, None, arvore_in)
    db.flush()
    return edital


def _criar_subarvore(db: Session, edital_id: int, pai_id: int | None, itens: list[dict[str, Any]]) -> None:
    if not isinstance(itens, list):
        raise Invalido("A árvore deve ser uma lista de temas")
    for ordem, item in enumerate(itens):
        if not isinstance(item, dict):
            raise Invalido("Cada tema deve ser um objeto")
        no = NoEdital(edital_id=edital_id, pai_id=pai_id, ordem=ordem, **_campos_no(item))
        db.add(no)
        db.flush()
        _criar_subarvore(db, edital_id, no.id, item.get("filhos") or [])


def atualizar(db: Session, conta: Conta, edital_id: int, mudancas: dict[str, Any]) -> Edital:
    """Metadados e configuração: só o dono. Inclui arquivar/desarquivar."""
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono(conta, edital)
    campos = {k: v for k, v in mudancas.items() if k in _CAMPOS_EDITAL}
    for chave in ("descricao_md", "texto_original_md", "observacoes_aluno_md"):
        if chave in campos and campos[chave] is None:
            campos[chave] = ""
    _validar_config(campos)
    for chave, valor in campos.items():
        setattr(edital, chave, valor)
    if "arquivado" in mudancas and mudancas["arquivado"] is not None:
        edital.arquivado = bool(mudancas["arquivado"])
    db.flush()
    return edital


# --------------------------------------------------------------------------- árvore


def _no_do_edital(db: Session, edital: Edital, no_id: int) -> NoEdital:
    no = db.get(NoEdital, no_id)
    if no is None or no.edital_id != edital.id:
        raise NaoEncontrado(f"Tema {no_id} não encontrado neste edital")
    return no


def _edital_editavel(db: Session, conta: Conta, edital_id: int) -> Edital:
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_dono_ou_professor(conta, edital)
    return edital


def criar_no(db: Session, conta: Conta, edital_id: int, dados: dict[str, Any]) -> NoEdital:
    edital = _edital_editavel(db, conta, edital_id)
    pai_id = dados.get("pai_id")
    if pai_id is not None:
        _no_do_edital(db, edital, pai_id)
    ordem = dados.get("ordem")
    if ordem is None:
        ordem = (
            db.scalar(
                select(func.coalesce(func.max(NoEdital.ordem), -1)).where(
                    NoEdital.edital_id == edital.id, NoEdital.pai_id.is_(None) if pai_id is None else NoEdital.pai_id == pai_id
                )
            )
            + 1
        )
    no = NoEdital(edital_id=edital.id, pai_id=pai_id, ordem=int(ordem), **_campos_no(dados))
    db.add(no)
    db.flush()
    return no


def atualizar_no(db: Session, conta: Conta, edital_id: int, no_id: int, mudancas: dict[str, Any]) -> NoEdital:
    """Renomear, mover (`pai_id`), reordenar (`ordem`) e alterar os demais campos."""
    edital = _edital_editavel(db, conta, edital_id)
    no = _no_do_edital(db, edital, no_id)
    for chave, valor in _campos_no(mudancas, parcial=True).items():
        setattr(no, chave, valor)
    if "pai_id" in mudancas:
        novo_pai = mudancas["pai_id"]
        if novo_pai is not None:
            _no_do_edital(db, edital, novo_pai)
            if novo_pai in ids_subarvore(nos_do_edital(db, edital.id), [no.id]):
                raise Invalido("Um tema não pode ser movido para dentro de si mesmo")
        no.pai_id = novo_pai
    if mudancas.get("ordem") is not None:
        no.ordem = _numero(mudancas["ordem"], "ordem", inteiro=True)
    db.flush()
    return no


def _remover_nos(
    db: Session, edital: Edital, ids: set[int], reclassificar_para: int | None, confirmar: bool
) -> dict[str, int]:
    """Remove os nós `ids`. Questões classificadas neles são reclassificadas ou perdem a classificação."""
    if not ids:
        return {"nos_removidos": 0, "questoes_afetadas": 0}
    afetadas = set(db.scalars(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(ids))))
    if afetadas:
        if reclassificar_para is not None:
            if reclassificar_para in ids:
                raise Invalido("O tema de destino da reclassificação também está sendo excluído")
            _no_do_edital(db, edital, reclassificar_para)
            ja_no_destino = set(
                db.scalars(
                    select(QuestaoNo.questao_id).where(
                        QuestaoNo.no_id == reclassificar_para, QuestaoNo.questao_id.in_(afetadas)
                    )
                )
            )
            db.add_all(QuestaoNo(questao_id=q, no_id=reclassificar_para) for q in afetadas - ja_no_destino)
        elif not confirmar:
            raise Conflito(
                f"{len(afetadas)} questão(ões) estão classificadas nos temas a excluir. "
                "Informe um tema para reclassificá-las ou confirme a remoção da classificação.",
                "no_com_questoes",
            )
        db.flush()
        db.execute(delete(QuestaoNo).where(QuestaoNo.no_id.in_(ids)))
    # Referências históricas: o texto fica, o vínculo com o tema some.
    for modelo in (ResumoAluno, ResumoProfessor, SessaoQuestao):
        db.execute(update(modelo).where(modelo.no_id.in_(ids)).values(no_id=None))
    db.execute(update(NoEdital).where(NoEdital.id.in_(ids)).values(pai_id=None))
    db.execute(delete(NoEdital).where(NoEdital.id.in_(ids)))
    db.expire_all()
    return {"nos_removidos": len(ids), "questoes_afetadas": len(afetadas)}


def excluir_no(
    db: Session,
    conta: Conta,
    edital_id: int,
    no_id: int,
    *,
    reclassificar_para: int | None = None,
    confirmar_remocao_classificacao: bool = False,
) -> dict[str, int]:
    """Exclui o tema e toda a sua subárvore."""
    edital = _edital_editavel(db, conta, edital_id)
    _no_do_edital(db, edital, no_id)
    ids = ids_subarvore(nos_do_edital(db, edital.id), [no_id])
    return _remover_nos(db, edital, ids, reclassificar_para, confirmar_remocao_classificacao)


def substituir_arvore(
    db: Session,
    conta: Conta,
    edital_id: int,
    nova: list[dict[str, Any]],
    *,
    reclassificar_para: int | None = None,
    confirmar_remocao_classificacao: bool = False,
) -> list[dict[str, Any]]:
    """Substitui a árvore inteira. Temas com `id` são mantidos (atualizados/movidos);
    sem `id` são criados; os ausentes são excluídos (com as regras de `excluir_no`)."""
    edital = _edital_editavel(db, conta, edital_id)
    existentes = {n.id: n for n in nos_do_edital(db, edital.id)}
    vistos: set[int] = set()

    def aplicar(itens: list[dict[str, Any]], pai_id: int | None) -> None:
        if not isinstance(itens, list):
            raise Invalido("A árvore deve ser uma lista de temas")
        for ordem, item in enumerate(itens):
            if not isinstance(item, dict):
                raise Invalido("Cada tema deve ser um objeto")
            no_id = item.get("id")
            if no_id is not None:
                no = existentes.get(no_id)
                if no is None:
                    raise NaoEncontrado(f"Tema {no_id} não encontrado neste edital")
                if no_id in vistos:
                    raise Invalido(f"Tema {no_id} aparece mais de uma vez na árvore")
                for chave, valor in _campos_no(item, parcial=True).items():
                    setattr(no, chave, valor)
                no.pai_id, no.ordem = pai_id, ordem
            else:
                no = NoEdital(edital_id=edital.id, pai_id=pai_id, ordem=ordem, **_campos_no(item))
                db.add(no)
                db.flush()
            vistos.add(no.id)
            aplicar(item.get("filhos") or [], no.id)

    aplicar(nova, None)
    db.flush()
    _remover_nos(db, edital, set(existentes) - vistos, reclassificar_para, confirmar_remocao_classificacao)
    return arvore(db, edital)


# --------------------------------------------------------------------------- cópia


def copiar(
    db: Session,
    aluno: Conta,
    edital_id: int,
    *,
    titulo: str | None = None,
    ciclo_intervalo_dias: int | None = None,
) -> Edital:
    """Cópia independente: estrutura, regras, formato, textos-base e questões (com classificação).
    Não copia professor, tentativas, resumos, recursos, correções nem fichas."""
    if aluno.papel != "aluno":
        raise SemPermissao("Apenas alunos copiam editais")
    origem = permissoes.obter_edital(db, aluno, edital_id)
    campos: dict[str, Any] = {"ciclo_intervalo_dias": ciclo_intervalo_dias or CICLO_INTERVALO_PADRAO}
    _validar_config(campos)
    novo = Edital(
        aluno_id=aluno.id,
        titulo=(titulo or "").strip() or origem.titulo,
        orgao=origem.orgao,
        cargo=origem.cargo,
        banca=origem.banca,
        ano=origem.ano,
        descricao_md=origem.descricao_md,
        texto_original_md=origem.texto_original_md,
        observacoes_aluno_md="",
        formato_prova=dict(origem.formato_prova or {}),
        ciclo_intervalo_dias=campos["ciclo_intervalo_dias"],
        pct_revisao_em_sessao=origem.pct_revisao_em_sessao,
        limiar_acerto_discursiva=origem.limiar_acerto_discursiva,
        regras_simulado=dict(origem.regras_simulado or {}),
        tempo_alvo_s=origem.tempo_alvo_s,  # o alvo é da prova; ligar o controle de tempo é escolha do novo dono
        copiado_de_edital_id=origem.id,
    )
    db.add(novo)
    db.flush()

    nos_origem = nos_do_edital(db, origem.id)
    filhos = mapa_filhos(nos_origem)
    mapa_no: dict[int, int] = {}

    def copiar_nos(pai_origem: int | None, pai_novo: int | None) -> None:
        for no in filhos.get(pai_origem, []):
            copia = NoEdital(edital_id=novo.id, pai_id=pai_novo, **{k: getattr(no, k) for k in (*_CAMPOS_NO, "ordem")})
            db.add(copia)
            db.flush()
            mapa_no[no.id] = copia.id
            copiar_nos(no.id, copia.id)

    copiar_nos(None, None)

    mapa_tb: dict[int, int] = {}
    for tb in db.scalars(select(TextoBase).where(TextoBase.edital_id == origem.id).order_by(TextoBase.id)):
        copia_tb = TextoBase(edital_id=novo.id, titulo=tb.titulo, conteudo_md=tb.conteudo_md)
        db.add(copia_tb)
        db.flush()
        mapa_tb[tb.id] = copia_tb.id

    from app.services.questoes import copiar_questao  # evita import circular

    for q in db.scalars(select(Questao).where(Questao.edital_id == origem.id).order_by(Questao.id)):
        copiar_questao(
            db,
            q,
            novo.id,
            nos=[mapa_no[n.id] for n in q.nos if n.id in mapa_no],
            texto_base_id=mapa_tb.get(q.texto_base_id) if q.texto_base_id else None,
            manter_anulada=True,
        )
    db.flush()
    return novo
