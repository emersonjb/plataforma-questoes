"""Banco de questões: criação, edição, gabarito/anulação, textos-base, busca e importação (SPEC §6.2)."""
from __future__ import annotations

import string
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Conta, Edital, NoEdital, Questao, QuestaoAlteracao, QuestaoNo, TextoBase
from app.services import assets, editais, permissoes, recalculo
from app.services.erros import Invalido, NaoEncontrado
from app.services.paginacao import paginar

ORIGENS = ("prova_anterior", "professor")
_CAMPOS_ORIGEM = ("origem_banca", "origem_orgao", "origem_cargo", "origem_ano", "origem_referencia")
_CAMPOS_CONTEUDO = ("enunciado_md", "texto_base_id", "alternativas", "padrao_resposta_md", "origem", *_CAMPOS_ORIGEM)


# --------------------------------------------------------------------------- serialização


def texto_base_dict(tb: TextoBase) -> dict[str, Any]:
    return {"id": tb.id, "edital_id": tb.edital_id, "titulo": tb.titulo, "conteudo_md": tb.conteudo_md}


def textos_da_questao(q: Questao) -> list[str | None]:
    return [
        q.enunciado_md,
        q.padrao_resposta_md,
        q.texto_base.conteudo_md if q.texto_base else None,
        *[a.get("texto_md") for a in (q.alternativas or [])],
    ]


def questao_dict(q: Questao, com_gabarito: bool = True, db: Session | None = None) -> dict[str, Any]:
    """Markdown bruto. Com `db`, inclui a lista de assets referenciados."""
    d: dict[str, Any] = {
        "id": q.id,
        "edital_id": q.edital_id,
        "tipo": q.tipo,
        "enunciado_md": q.enunciado_md,
        "texto_base": texto_base_dict(q.texto_base) if q.texto_base else None,
        "alternativas": q.alternativas,
        "anulada": q.anulada,
        "origem": q.origem,
        **{c: getattr(q, c) for c in _CAMPOS_ORIGEM},
        "autor_professor_id": q.autor_professor_id,
        "copiada_de_questao_id": q.copiada_de_questao_id,
        "nos": [{"id": n.id, "codigo": n.codigo, "titulo": n.titulo} for n in q.nos],
        "criado_em": q.criado_em,
        "atualizado_em": q.atualizado_em,
    }
    if com_gabarito:
        d["gabarito"] = q.gabarito
        d["padrao_resposta_md"] = q.padrao_resposta_md
    if db is not None:
        d["assets"] = assets.referenciados(db, *textos_da_questao(q))
    return d


def descricao_origem(q: Questao) -> str:
    if q.origem == "professor":
        return "Elaborada pelo professor"
    partes = [q.origem_banca, q.origem_orgao, q.origem_cargo, str(q.origem_ano) if q.origem_ano else None]
    texto = " · ".join(p for p in partes if p)
    if q.origem_referencia:
        texto = f"{texto} · {q.origem_referencia}" if texto else q.origem_referencia
    return texto or "Prova anterior"


# --------------------------------------------------------------------------- validação


def _texto(valor: Any, nome: str, obrigatorio: bool = True) -> str | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obrigatorio:
            raise Invalido(f"{nome} é obrigatório")
        return None
    if not isinstance(valor, str):
        raise Invalido(f"{nome} deve ser texto")
    return valor


def _normalizar_alternativas(bruto: Any) -> list[dict[str, str]]:
    if not isinstance(bruto, list) or len(bruto) < 2:
        raise Invalido("Questão de múltipla escolha precisa de pelo menos 2 alternativas")
    if len(bruto) > 26:
        raise Invalido("No máximo 26 alternativas")
    alternativas = []
    for i, item in enumerate(bruto):
        if isinstance(item, str):
            item = {"texto_md": item}
        if not isinstance(item, dict):
            raise Invalido("Cada alternativa deve ter letra e texto_md")
        letra = str(item.get("letra") or string.ascii_uppercase[i]).strip().upper()
        if len(letra) != 1 or letra not in string.ascii_uppercase:
            raise Invalido(f"Letra de alternativa inválida: {letra}")
        alternativas.append({"letra": letra, "texto_md": _texto(item.get("texto_md"), f"Texto da alternativa {letra}")})
    letras = [a["letra"] for a in alternativas]
    if len(set(letras)) != len(letras):
        raise Invalido("Letras de alternativas repetidas")
    return alternativas


def _validar_gabarito(tipo: str, gabarito: Any, alternativas: list[dict[str, str]] | None) -> str | None:
    if tipo == "discursiva":
        if gabarito not in (None, ""):
            raise Invalido("Questão discursiva não tem gabarito; use padrao_resposta_md")
        return None
    gabarito = str(gabarito or "").strip().upper()
    if tipo == "certo_errado":
        if gabarito not in ("C", "E"):
            raise Invalido("Gabarito de questão certo/errado deve ser 'C' ou 'E'")
    elif gabarito not in {a["letra"] for a in alternativas or []}:
        raise Invalido("O gabarito deve ser a letra de uma das alternativas")
    return gabarito


def _validar_origem(campos: dict[str, Any]) -> None:
    if campos.get("origem") not in ORIGENS:
        raise Invalido("origem é obrigatória: 'prova_anterior' ou 'professor'")
    for c in ("origem_banca", "origem_orgao", "origem_cargo", "origem_referencia"):
        if campos.get(c) is not None:
            campos[c] = str(campos[c]).strip()[:255] or None
    if campos.get("origem_ano") is not None:
        try:
            campos["origem_ano"] = int(campos["origem_ano"])
        except (TypeError, ValueError) as e:
            raise Invalido("origem_ano deve ser um ano") from e
    if campos["origem"] == "prova_anterior" and not any(
        campos.get(c) for c in ("origem_banca", "origem_orgao", "origem_cargo", "origem_ano")
    ):
        raise Invalido("Questão de prova anterior precisa de banca, órgão, cargo ou ano de origem")


def _nos_validos(db: Session, edital: Edital, ids: Any, exigir: bool = True) -> list[NoEdital]:
    if ids is None:
        ids = []
    if not isinstance(ids, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in ids):
        raise Invalido("nos deve ser uma lista de ids de temas")
    ids = list(dict.fromkeys(ids))
    nos = list(db.scalars(select(NoEdital).where(NoEdital.id.in_(ids), NoEdital.edital_id == edital.id))) if ids else []
    if len(nos) != len(ids):
        faltando = sorted(set(ids) - {n.id for n in nos})
        raise Invalido(f"Temas inexistentes neste edital: {faltando}")
    if exigir and not nos and db.scalar(select(NoEdital.id).where(NoEdital.edital_id == edital.id).limit(1)):
        raise Invalido("Classifique a questão em pelo menos um tema do edital")
    return nos


def _texto_base_valido(db: Session, edital: Edital, texto_base_id: Any) -> int | None:
    if texto_base_id is None:
        return None
    tb = db.get(TextoBase, texto_base_id) if isinstance(texto_base_id, int) else None
    if tb is None or tb.edital_id != edital.id:
        raise Invalido(f"Texto-base {texto_base_id} não existe neste edital")
    return tb.id


def _normalizar_nova(db: Session, edital: Edital, dados: dict[str, Any]) -> tuple[dict[str, Any], list[NoEdital]]:
    if not isinstance(dados, dict):
        raise Invalido("Cada questão deve ser um objeto")
    tipo = dados.get("tipo")
    if tipo not in editais.TIPOS_QUESTAO:
        raise Invalido(f"tipo deve ser um de: {', '.join(editais.TIPOS_QUESTAO)}")
    campos: dict[str, Any] = {"tipo": tipo, "enunciado_md": _texto(dados.get("enunciado_md"), "enunciado_md")}
    campos["alternativas"] = _normalizar_alternativas(dados.get("alternativas")) if tipo == "multipla_escolha" else None
    if tipo != "multipla_escolha" and dados.get("alternativas"):
        raise Invalido("Apenas questões de múltipla escolha têm alternativas")
    campos["gabarito"] = _validar_gabarito(tipo, dados.get("gabarito"), campos["alternativas"])
    campos["padrao_resposta_md"] = _texto(dados.get("padrao_resposta_md"), "padrao_resposta_md", obrigatorio=False)
    campos["texto_base_id"] = _texto_base_valido(db, edital, dados.get("texto_base_id"))
    campos["origem"] = dados.get("origem")
    for c in _CAMPOS_ORIGEM:
        campos[c] = dados.get(c)
    _validar_origem(campos)
    return campos, _nos_validos(db, edital, dados.get("nos"))


# --------------------------------------------------------------------------- acesso


def _carregar(db: Session, questao_id: int) -> Questao:
    q = db.get(Questao, questao_id)
    if q is None:
        raise NaoEncontrado(f"Questão {questao_id} não encontrada")
    return q


def obter(db: Session, conta: Conta, questao_id: int) -> Questao:
    permissoes.exigir_leitor(conta)
    return _carregar(db, questao_id)


def _para_professor(db: Session, professor: Conta, questao_id: int) -> Questao:
    q = _carregar(db, questao_id)
    permissoes.exigir_professor_vinculado(professor, q.edital)
    return q


def _edital_do_professor(db: Session, professor: Conta, edital_id: int) -> Edital:
    edital = permissoes.obter_edital(db, professor, edital_id)
    permissoes.exigir_professor_vinculado(professor, edital)
    return edital


# --------------------------------------------------------------------------- textos-base


def criar_texto_base(db: Session, professor: Conta, edital_id: int, titulo: str | None, conteudo_md: str) -> TextoBase:
    edital = _edital_do_professor(db, professor, edital_id)
    tb = TextoBase(edital_id=edital.id, titulo=(titulo or "").strip()[:255], conteudo_md=_texto(conteudo_md, "conteudo_md"))
    db.add(tb)
    db.flush()
    return tb


def editar_texto_base(
    db: Session, professor: Conta, texto_base_id: int, titulo: str | None = None, conteudo_md: str | None = None
) -> TextoBase:
    tb = db.get(TextoBase, texto_base_id)
    if tb is None:
        raise NaoEncontrado("Texto-base não encontrado")
    _edital_do_professor(db, professor, tb.edital_id)
    if titulo is not None:
        tb.titulo = titulo.strip()[:255]
    if conteudo_md is not None:
        tb.conteudo_md = _texto(conteudo_md, "conteudo_md")
    db.flush()
    return tb


def listar_textos_base(db: Session, conta: Conta, edital_id: int) -> list[TextoBase]:
    edital = permissoes.obter_edital(db, conta, edital_id)
    return list(db.scalars(select(TextoBase).where(TextoBase.edital_id == edital.id).order_by(TextoBase.id)))


# --------------------------------------------------------------------------- criação e edição


def criar_lote(db: Session, professor: Conta, edital_id: int, itens: list[dict[str, Any]]) -> list[Questao]:
    """Cria várias questões de uma vez (tudo ou nada). Não há rascunho: entram no banco."""
    edital = _edital_do_professor(db, professor, edital_id)
    if not isinstance(itens, list) or not itens:
        raise Invalido("Envie ao menos uma questão")
    criadas = []
    for indice, dados in enumerate(itens):
        try:
            campos, nos = _normalizar_nova(db, edital, dados)
        except Invalido as e:
            raise Invalido(f"Questão {indice + 1}: {e.mensagem}") from e
        q = Questao(
            edital_id=edital.id,
            autor_professor_id=professor.id if campos["origem"] == "professor" else None,
            nos=nos,
            **campos,
        )
        db.add(q)
        criadas.append(q)
    db.flush()
    return criadas


def _registrar(
    db: Session,
    q: Questao,
    professor: Conta,
    tipo: str,
    antes: Any,
    depois: Any,
    motivo_md: str | None,
    recurso_id: int | None = None,
) -> None:
    db.add(
        QuestaoAlteracao(
            questao_id=q.id,
            professor_id=professor.id,
            tipo=tipo,
            antes=antes,
            depois=depois,
            motivo_md=motivo_md or "",
            recurso_id=recurso_id,
        )
    )


def editar(db: Session, professor: Conta, questao_id: int, mudancas: dict[str, Any], motivo_md: str | None = None) -> Questao:
    """Edita conteúdo e classificação. Gabarito e anulação têm operações próprias."""
    q = _para_professor(db, professor, questao_id)
    if "tipo" in mudancas and mudancas["tipo"] != q.tipo:
        raise Invalido("O tipo da questão não pode ser alterado; crie outra questão")
    if "gabarito" in mudancas or "anulada" in mudancas:
        raise Invalido("Use as operações de alterar gabarito e de anular questão")
    novos: dict[str, Any] = {}
    if "enunciado_md" in mudancas:
        novos["enunciado_md"] = _texto(mudancas["enunciado_md"], "enunciado_md")
    if "alternativas" in mudancas:
        if q.tipo != "multipla_escolha":
            raise Invalido("Apenas questões de múltipla escolha têm alternativas")
        novos["alternativas"] = _normalizar_alternativas(mudancas["alternativas"])
        if q.gabarito not in {a["letra"] for a in novos["alternativas"]}:
            raise Invalido("As novas alternativas não contêm a letra do gabarito atual; altere o gabarito antes")
    if "padrao_resposta_md" in mudancas:
        novos["padrao_resposta_md"] = _texto(mudancas["padrao_resposta_md"], "padrao_resposta_md", obrigatorio=False)
    if "texto_base_id" in mudancas:
        novos["texto_base_id"] = _texto_base_valido(db, q.edital, mudancas["texto_base_id"])
    if "origem" in mudancas or any(c in mudancas for c in _CAMPOS_ORIGEM):
        origem = {"origem": mudancas.get("origem", q.origem)}
        for c in _CAMPOS_ORIGEM:
            origem[c] = mudancas.get(c, getattr(q, c))
        _validar_origem(origem)
        novos.update(origem)

    antes = {c: getattr(q, c) for c in novos if getattr(q, c) != novos[c]}
    if antes:
        depois = {c: novos[c] for c in antes}
        for c, v in depois.items():
            setattr(q, c, v)
        if "origem" in depois:
            q.autor_professor_id = professor.id if q.origem == "professor" else None
        _registrar(db, q, professor, "conteudo", antes, depois, motivo_md)

    if "nos" in mudancas:
        nos = _nos_validos(db, q.edital, mudancas["nos"])
        ids_antes, ids_depois = sorted(n.id for n in q.nos), sorted(n.id for n in nos)
        if ids_antes != ids_depois:
            q.nos = nos
            _registrar(db, q, professor, "classificacao", {"nos": ids_antes}, {"nos": ids_depois}, motivo_md)
    db.flush()
    return q


def _exigir_motivo(motivo_md: str | None) -> str:
    if not motivo_md or not motivo_md.strip():
        raise Invalido("Informe o motivo da alteração")
    return motivo_md


def alterar_gabarito(
    db: Session, professor: Conta, questao_id: int, novo_gabarito: str, motivo_md: str, recurso_id: int | None = None
) -> Questao:
    q = _para_professor(db, professor, questao_id)
    motivo_md = _exigir_motivo(motivo_md)
    if q.tipo == "discursiva":
        raise Invalido("Questão discursiva não tem gabarito")
    novo = _validar_gabarito(q.tipo, novo_gabarito, q.alternativas)
    if novo == q.gabarito:
        raise Invalido("O novo gabarito é igual ao atual")
    _registrar(db, q, professor, "gabarito", {"gabarito": q.gabarito}, {"gabarito": novo}, motivo_md, recurso_id)
    q.gabarito = novo
    db.flush()
    recalculo.recalcular_questao(db, q)
    return q


def anular(db: Session, professor: Conta, questao_id: int, motivo_md: str, recurso_id: int | None = None) -> Questao:
    q = _para_professor(db, professor, questao_id)
    motivo_md = _exigir_motivo(motivo_md)
    if q.anulada:
        raise Invalido("A questão já está anulada")
    _registrar(db, q, professor, "anulacao", {"anulada": False}, {"anulada": True}, motivo_md, recurso_id)
    q.anulada = True
    db.flush()
    recalculo.recalcular_questao(db, q)
    return q


def reativar(db: Session, professor: Conta, questao_id: int, motivo_md: str) -> Questao:
    q = _para_professor(db, professor, questao_id)
    motivo_md = _exigir_motivo(motivo_md)
    if not q.anulada:
        raise Invalido("A questão não está anulada")
    _registrar(db, q, professor, "reativacao", {"anulada": True}, {"anulada": False}, motivo_md)
    q.anulada = False
    db.flush()
    recalculo.recalcular_questao(db, q)
    return q


def historico(db: Session, conta: Conta, questao_id: int) -> list[dict[str, Any]]:
    q = obter(db, conta, questao_id)
    linhas = db.scalars(select(QuestaoAlteracao).where(QuestaoAlteracao.questao_id == q.id).order_by(QuestaoAlteracao.id))
    return [
        {
            "id": a.id,
            "tipo": a.tipo,
            "antes": a.antes,
            "depois": a.depois,
            "motivo_md": a.motivo_md,
            "professor_id": a.professor_id,
            "recurso_id": a.recurso_id,
            "criado_em": a.criado_em,
        }
        for a in linhas
    ]


# --------------------------------------------------------------------------- listagem e busca


def _filtrar(q, *, tipo: str | None, origem: str | None, anulada: bool | None, texto: str | None):
    if tipo:
        q = q.where(Questao.tipo == tipo)
    if origem:
        q = q.where(Questao.origem == origem)
    if anulada is not None:
        q = q.where(Questao.anulada.is_(anulada))
    if texto and texto.strip():
        q = q.where(Questao.enunciado_md.ilike(f"%{texto.strip()}%"))
    return q


def listar(
    db: Session,
    conta: Conta,
    edital_id: int,
    *,
    no_id: int | None = None,
    sem_classificacao: bool = False,
    tipo: str | None = None,
    origem: str | None = None,
    anulada: bool | None = None,
    texto: str | None = None,
    cursor: str | None = None,
    limite: int | None = None,
) -> tuple[list[Questao], str | None]:
    """Questões de um edital. `no_id` inclui a subárvore do tema."""
    edital = permissoes.obter_edital(db, conta, edital_id)
    q = select(Questao).where(Questao.edital_id == edital.id).options(selectinload(Questao.nos))
    if no_id is not None:
        ids = editais.ids_subarvore(editais.nos_do_edital(db, edital.id), [no_id])
        q = q.where(Questao.id.in_(select(QuestaoNo.questao_id).where(QuestaoNo.no_id.in_(ids))))
    if sem_classificacao:
        q = q.where(Questao.id.not_in(select(QuestaoNo.questao_id)))
    q = _filtrar(q, tipo=tipo, origem=origem, anulada=anulada, texto=texto)
    return paginar(db, q, Questao.id, cursor, limite)


def buscar(
    db: Session,
    conta: Conta,
    *,
    texto: str | None = None,
    edital_id: int | None = None,
    excluir_edital_id: int | None = None,
    tipo: str | None = None,
    origem: str | None = None,
    banca: str | None = None,
    orgao: str | None = None,
    cargo: str | None = None,
    ano: int | None = None,
    cursor: str | None = None,
    limite: int | None = None,
) -> tuple[list[Questao], str | None]:
    """Busca em todos os editais da instância (para importar cópias)."""
    permissoes.exigir_leitor(conta)
    q = select(Questao).options(selectinload(Questao.nos))
    if edital_id is not None:
        q = q.where(Questao.edital_id == edital_id)
    if excluir_edital_id is not None:
        q = q.where(Questao.edital_id != excluir_edital_id)
    q = _filtrar(q, tipo=tipo, origem=origem, anulada=False, texto=None)
    if texto and texto.strip():
        termo = f"%{texto.strip()}%"
        q = q.outerjoin(TextoBase, TextoBase.id == Questao.texto_base_id).where(
            or_(Questao.enunciado_md.ilike(termo), TextoBase.conteudo_md.ilike(termo))
        )
    for coluna, valor in ((Questao.origem_banca, banca), (Questao.origem_orgao, orgao), (Questao.origem_cargo, cargo)):
        if valor and valor.strip():
            q = q.where(coluna.ilike(f"%{valor.strip()}%"))
    if ano is not None:
        q = q.where(Questao.origem_ano == ano)
    return paginar(db, q, Questao.id, cursor, limite)


# --------------------------------------------------------------------------- cópia e importação


def copiar_questao(
    db: Session,
    origem: Questao,
    edital_destino_id: int,
    *,
    nos: list[int],
    texto_base_id: int | None,
    manter_anulada: bool,
) -> Questao:
    """Cópia independente; `copiada_de_questao_id` serve só para rastreabilidade."""
    copia = Questao(
        edital_id=edital_destino_id,
        tipo=origem.tipo,
        enunciado_md=origem.enunciado_md,
        texto_base_id=texto_base_id,
        alternativas=[dict(a) for a in origem.alternativas] if origem.alternativas else None,
        gabarito=origem.gabarito,
        padrao_resposta_md=origem.padrao_resposta_md,
        anulada=origem.anulada if manter_anulada else False,
        origem=origem.origem,
        **{c: getattr(origem, c) for c in _CAMPOS_ORIGEM},
        autor_professor_id=origem.autor_professor_id,
        copiada_de_questao_id=origem.id,
    )
    db.add(copia)
    db.flush()
    db.add_all(QuestaoNo(questao_id=copia.id, no_id=n) for n in dict.fromkeys(nos))
    return copia


def importar(db: Session, professor: Conta, edital_id: int, itens: list[dict[str, Any]]) -> dict[str, Any]:
    """Importa cópias de questões de outros editais, classificando-as nos temas do edital de destino.

    `itens`: [{"questao_id": int, "nos": [ids de temas do destino]}]. Questões anuladas ou já
    importadas para este edital são ignoradas e relatadas."""
    edital = _edital_do_professor(db, professor, edital_id)
    if not isinstance(itens, list) or not itens:
        raise Invalido("Informe ao menos uma questão para importar")
    ja_importadas = set(
        db.scalars(
            select(Questao.copiada_de_questao_id).where(
                Questao.edital_id == edital.id, Questao.copiada_de_questao_id.is_not(None)
            )
        )
    )
    textos_destino = {
        tb.conteudo_md: tb.id for tb in db.scalars(select(TextoBase).where(TextoBase.edital_id == edital.id))
    }
    criadas: list[Questao] = []
    ignoradas: list[dict[str, Any]] = []
    for indice, item in enumerate(itens):
        if not isinstance(item, dict) or not isinstance(item.get("questao_id"), int):
            raise Invalido(f"Item {indice + 1}: informe questao_id")
        origem = db.get(Questao, item["questao_id"])
        if origem is None:
            raise NaoEncontrado(f"Item {indice + 1}: questão {item['questao_id']} não encontrada")
        if origem.edital_id == edital.id:
            ignoradas.append({"questao_id": origem.id, "motivo": "já pertence a este edital"})
            continue
        if origem.anulada:
            ignoradas.append({"questao_id": origem.id, "motivo": "questão anulada na origem"})
            continue
        if origem.id in ja_importadas:
            ignoradas.append({"questao_id": origem.id, "motivo": "já importada para este edital"})
            continue
        try:
            nos = _nos_validos(db, edital, item.get("nos"))
        except Invalido as e:
            raise Invalido(f"Item {indice + 1}: {e.mensagem}") from e
        texto_base_id = None
        if origem.texto_base is not None:
            # Textos-base idênticos são reaproveitados no destino, para continuarem compartilhados.
            texto_base_id = textos_destino.get(origem.texto_base.conteudo_md)
            if texto_base_id is None:
                tb = TextoBase(edital_id=edital.id, titulo=origem.texto_base.titulo, conteudo_md=origem.texto_base.conteudo_md)
                db.add(tb)
                db.flush()
                texto_base_id = textos_destino[tb.conteudo_md] = tb.id
        criadas.append(
            copiar_questao(db, origem, edital.id, nos=[n.id for n in nos], texto_base_id=texto_base_id, manter_anulada=False)
        )
        ja_importadas.add(origem.id)
    db.flush()
    return {"criadas": criadas, "ignoradas": ignoradas}
