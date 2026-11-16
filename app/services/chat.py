"""Chat do edital entre o aluno dono e o professor vinculado (SPEC §6.12).

Um chat por edital, dividido em conversas. O servidor numera as mensagens na ordem de chegada;
a origem (`site` ou `agente`) vem da via, nunca do cliente. Nenhum componente espera mensagens:
o professor responde quando o aluno aciona o agente.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Conta, Conversa, Edital, LeituraChat, Mensagem
from app.services import assets, materiais, permissoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from app.tempo import agora

LIMITE_CONTEUDO = 20_000
LIMITE_CHAVE = 100
ORIGENS = ("site", "agente")
PAGINA_PADRAO = 50
PAGINA_MAX = 200


# --------------------------------------------------------------------------- acesso


def edital_do_chat(db: Session, conta: Conta, edital_id: int) -> Edital:
    """Chat privado: só o aluno dono e o professor vinculado (nem outros alunos e professores, nem o admin)."""
    edital = permissoes.obter_edital(db, conta, edital_id)
    permissoes.exigir_participante_do_chat(conta, edital)
    return edital


def _conversa(db: Session, conta: Conta, conversa_id: int) -> tuple[Conversa, Edital]:
    c = db.get(Conversa, conversa_id)
    if c is None:
        raise NaoEncontrado("Conversa não encontrada")
    return c, edital_do_chat(db, conta, c.edital_id)


def _lado(conta: Conta) -> str:
    return "aluno" if conta.papel == "aluno" else "professor"


# --------------------------------------------------------------------------- consultas


def conversa_aberta(db: Session, edital_id: int) -> Conversa | None:
    return db.scalar(select(Conversa).where(Conversa.edital_id == edital_id, Conversa.status == "aberta"))


def ultima_conversa(db: Session, edital_id: int) -> Conversa | None:
    return db.scalar(select(Conversa).where(Conversa.edital_id == edital_id).order_by(Conversa.numero.desc()).limit(1))


def ultimo_numero(db: Session, edital_id: int) -> int:
    return db.scalar(select(func.coalesce(func.max(Mensagem.numero), 0)).where(Mensagem.edital_id == edital_id))


def _ultimo_do_lado(db: Session, edital_id: int, lado: str) -> int:
    return db.scalar(
        select(func.coalesce(func.max(Mensagem.numero), 0)).where(Mensagem.edital_id == edital_id, Mensagem.lado == lado)
    )


def mensagens_sem_resposta(db: Session, edital_id: int) -> list[Mensagem]:
    """Mensagens do aluno posteriores à última do professor, na conversa aberta ou numa já encerrada."""
    ultima_do_professor = _ultimo_do_lado(db, edital_id, "professor")
    return list(
        db.scalars(
            select(Mensagem)
            .where(Mensagem.edital_id == edital_id, Mensagem.lado == "aluno", Mensagem.numero > ultima_do_professor)
            .order_by(Mensagem.numero)
        )
    )


def ultima_sem_resposta(db: Session, edital_id: int) -> int | None:
    """Número da mensagem do aluno mais recente ainda sem resposta (o `em_resposta_a` esperado)."""
    do_aluno = _ultimo_do_lado(db, edital_id, "aluno")
    return do_aluno if do_aluno > _ultimo_do_lado(db, edital_id, "professor") else None


def novas_do_professor(db: Session, edital: Edital) -> int:
    """Mensagens do professor feitas pelo site que o aluno ainda não viu na página do chat.
    As de origem `agente` não contam: foram escritas com o aluno presente no "Conversar agora"."""
    leitura = db.get(LeituraChat, (edital.id, edital.aluno_id))
    lido = leitura.ultimo_numero_lido if leitura else 0
    return db.scalar(
        select(func.count(Mensagem.id)).where(
            Mensagem.edital_id == edital.id,
            Mensagem.lado == "professor",
            Mensagem.origem == "site",
            Mensagem.numero > lido,
        )
    )


def marcar_lido(db: Session, conta: Conta, edital: Edital) -> None:
    """Chamado quando a página do chat é aberta (ou atualizada) por um dos participantes."""
    numero = ultimo_numero(db, edital.id)
    leitura = db.get(LeituraChat, (edital.id, conta.id))
    if leitura is None:
        db.add(LeituraChat(edital_id=edital.id, conta_id=conta.id, ultimo_numero_lido=numero))
    elif leitura.ultimo_numero_lido < numero:
        leitura.ultimo_numero_lido = numero
    db.flush()


def mensagem_por_chave(db: Session, conta: Conta, edital_id: int, chave: str) -> Mensagem | None:
    """Mensagem já gravada por este autor com esta chave (formulário enviado duas vezes, nova tentativa)."""
    return db.scalar(
        select(Mensagem).where(
            Mensagem.edital_id == edital_id, Mensagem.autor_id == conta.id, Mensagem.chave_idempotencia == str(chave).strip()
        )
    )


def conversas_a_tratar(db: Session, edital_id: int) -> list[Conversa]:
    return list(
        db.scalars(select(Conversa).where(Conversa.edital_id == edital_id, Conversa.status == "encerrada").order_by(Conversa.numero))
    )


# --------------------------------------------------------------------------- registro


def _conteudo(valor: Any) -> str:
    """Guardado literalmente (só CRLF vira LF): a mensagem do aluno vinda do agente é cópia fiel."""
    if not isinstance(valor, str):
        raise Invalido("conteudo_md deve ser texto")
    texto = valor.replace("\r\n", "\n")
    if not texto.strip():
        raise Invalido("A mensagem está vazia")
    if len(texto) > LIMITE_CONTEUDO:
        raise Invalido(f"A mensagem passa de {LIMITE_CONTEUDO} caracteres", "mensagem_longa")
    return texto


def _chave(valor: Any) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise Invalido("Informe a chave_idempotencia da mensagem")
    chave = valor.strip()
    if len(chave) > LIMITE_CHAVE:
        raise Invalido(f"chave_idempotencia passa de {LIMITE_CHAVE} caracteres")
    return chave


def _ids(valor: Any) -> list[int]:
    if valor is None:
        return []
    if not isinstance(valor, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in valor):
        raise Invalido("materiais deve ser uma lista de ids")
    return list(dict.fromkeys(valor))


def _verificar_ordem(db: Session, edital: Edital, lado: str, origem: str, em_resposta_a: int | None) -> None:
    """A resposta do professor registrada pelo agente depende do número da mensagem do aluno (SPEC §6.12.2):
    as duas gravações não podem ser feitas em paralelo nem invertidas."""
    if lado == "aluno":
        if em_resposta_a is not None:
            raise Invalido("em_resposta_a só vale para mensagens do professor")
        return
    if origem == "site":
        if em_resposta_a is not None:
            alvo = db.scalar(select(Mensagem).where(Mensagem.edital_id == edital.id, Mensagem.numero == em_resposta_a))
            if alvo is None or alvo.lado != "aluno":
                raise Invalido("em_resposta_a deve ser o número de uma mensagem do aluno neste chat")
        return
    pendente = ultima_sem_resposta(db, edital.id)
    if em_resposta_a == pendente:
        return
    if em_resposta_a is not None and em_resposta_a > ultimo_numero(db, edital.id):
        raise Conflito(
            f"A mensagem nº {em_resposta_a} ainda não existe. Registre primeiro a mensagem do aluno "
            "(registrar_mensagem, no servidor do aluno) e use o número devolvido.",
            "fora_de_ordem",
        )
    if pendente is None:
        raise Conflito(
            f"Não há mensagem do aluno sem resposta: a nº {em_resposta_a} já foi respondida. Se o professor está "
            "tomando a iniciativa, deixe em_resposta_a vazio; se esta é uma nova tentativa, reuse a mesma chave_idempotencia.",
            "fora_de_ordem",
        )
    if em_resposta_a is None:
        raise Conflito(
            f"Há mensagem do aluno sem resposta (nº {pendente}). Registre a resposta com em_resposta_a={pendente}.",
            "fora_de_ordem",
        )
    raise Conflito(
        f"A mensagem do aluno mais recente é a nº {pendente}, não a nº {em_resposta_a}. "
        "Releia a conversa (ler_conversa), mostre ao aluno o que chegou e refaça a resposta.",
        "fora_de_ordem",
    )


def registrar(
    db: Session,
    conta: Conta,
    edital_id: int,
    conteudo_md: Any,
    chave_idempotencia: Any,
    origem: str,
    em_resposta_a: Any = None,
    materiais_ids: Any = None,
) -> tuple[Mensagem, bool]:
    """Grava uma mensagem. Devolve (mensagem, nova). A mesma chave com o mesmo conteúdo devolve a
    mensagem já gravada (nova tentativa após falha); com outro conteúdo, 409 `chave_reutilizada`."""
    if origem not in ORIGENS:
        raise ValueError(f"origem inválida: {origem}")
    edital = edital_do_chat(db, conta, edital_id)
    lado = _lado(conta)
    conteudo = _conteudo(conteudo_md)
    chave = _chave(chave_idempotencia)
    ids = _ids(materiais_ids)
    if ids and lado != "professor":
        raise SemPermissao("Só o professor envia materiais")
    if em_resposta_a is not None and (isinstance(em_resposta_a, bool) or not isinstance(em_resposta_a, int)):
        raise Invalido("em_resposta_a deve ser o número de uma mensagem")

    existente = db.scalar(
        select(Mensagem).where(
            Mensagem.edital_id == edital.id, Mensagem.autor_id == conta.id, Mensagem.chave_idempotencia == chave
        )
    )
    if existente is not None:
        if existente.conteudo_md == conteudo and sorted(m.id for m in existente.materiais) == sorted(ids):
            return existente, False
        raise Conflito(
            f"A chave_idempotencia '{chave}' já foi usada na mensagem nº {existente.numero}, com outro conteúdo. "
            "Use uma chave nova para uma mensagem nova.",
            "chave_reutilizada",
        )

    if edital.arquivado:
        raise Invalido("Edital arquivado: o chat está somente para leitura. Reative o edital para conversar.", "edital_arquivado")
    _verificar_ordem(db, edital, lado, origem, em_resposta_a)
    anexos = materiais.para_anexar(db, conta, edital, ids) if ids else []

    conversa = conversa_aberta(db, edital.id)
    if conversa is None:
        anterior = ultima_conversa(db, edital.id)
        conversa = Conversa(edital_id=edital.id, numero=(anterior.numero if anterior else 0) + 1, status="aberta", aberta_em=agora())
        db.add(conversa)
        db.flush()
    mensagem = Mensagem(
        edital_id=edital.id,
        conversa_id=conversa.id,
        numero=ultimo_numero(db, edital.id) + 1,
        autor_id=conta.id,
        lado=lado,
        conteudo_md=conteudo,
        origem=origem,
        chave_idempotencia=chave,
        em_resposta_a=em_resposta_a,
    )
    db.add(mensagem)
    db.flush()
    for m in anexos:
        m.mensagem_id = mensagem.id
    db.flush()
    db.refresh(mensagem)
    return mensagem, True


def encerrar(db: Session, conta: Conta, conversa_id: int) -> Conversa:
    """O aluno ou o professor vinculado encerra a conversa aberta; registra quem e quando."""
    conversa, _ = _conversa(db, conta, conversa_id)
    if conversa.status != "aberta":
        raise Conflito(f"A conversa nº {conversa.numero} já está encerrada", "conversa_encerrada")
    conversa.status, conversa.encerrada_em, conversa.encerrada_por = "encerrada", agora(), conta.id
    db.flush()
    return conversa


def marcar_tratada(db: Session, professor: Conta, conversa_id: int) -> Conversa:
    """Depois de ampliar as fichas com o que a conversa revelou. Repetir a chamada não muda nada."""
    conversa, edital = _conversa(db, professor, conversa_id)
    permissoes.exigir_professor_vinculado(professor, edital)
    if conversa.status == "aberta":
        raise Conflito("Encerre a conversa antes de tratá-la", "conversa_aberta")
    if conversa.status == "encerrada":
        conversa.status, conversa.tratada_em, conversa.tratada_por = "tratada", agora(), professor.id
        db.flush()
    return conversa


# --------------------------------------------------------------------------- leitura


def _pagina(limite: Any) -> int:
    if limite is None:
        return PAGINA_PADRAO
    if isinstance(limite, bool) or not isinstance(limite, int):
        raise Invalido("limite deve ser inteiro")
    return max(1, min(limite, PAGINA_MAX))


def mensagens(
    db: Session, conta: Conta, edital_id: int, conversa_id: int | None = None, antes_de: int | None = None, limite: Any = None
) -> tuple[list[Mensagem], int | None]:
    """Página de mensagens em ordem crescente. Devolve também o `antes_de` da página anterior, se houver."""
    edital = edital_do_chat(db, conta, edital_id)
    q = select(Mensagem).where(Mensagem.edital_id == edital.id)
    if conversa_id is not None:
        conversa = db.get(Conversa, conversa_id)
        if conversa is None or conversa.edital_id != edital.id:
            raise NaoEncontrado("Conversa não encontrada neste edital")
        q = q.where(Mensagem.conversa_id == conversa.id)
    if antes_de is not None:
        q = q.where(Mensagem.numero < antes_de)
    n = _pagina(limite)
    itens = list(db.scalars(q.order_by(Mensagem.numero.desc()).limit(n + 1)))
    mais = len(itens) > n
    itens = list(reversed(itens[:n]))
    return itens, (itens[0].numero if mais and itens else None)


def listar_conversas(db: Session, conta: Conta, edital_id: int, limite: Any = None, antes_de: int | None = None) -> tuple[list[Conversa], int | None]:
    edital = edital_do_chat(db, conta, edital_id)
    q = select(Conversa).where(Conversa.edital_id == edital.id)
    if antes_de is not None:
        q = q.where(Conversa.numero < antes_de)
    n = _pagina(limite)
    itens = list(db.scalars(q.order_by(Conversa.numero.desc()).limit(n + 1)))
    mais = len(itens) > n
    itens = itens[:n]
    return itens, (itens[-1].numero if mais and itens else None)


def _quem(conta: Conta | None) -> dict[str, Any] | None:
    return None if conta is None else {"id": conta.id, "nome_exibicao": conta.nome_exibicao, "papel": conta.papel}


def conversa_dict(c: Conversa) -> dict[str, Any]:
    return {
        "id": c.id,
        "numero": c.numero,
        "status": c.status,
        "aberta_em": c.aberta_em,
        "encerrada_em": c.encerrada_em,
        "encerrada_por": _quem(c.quem_encerrou),
        "tratada_em": c.tratada_em,
        "tratada_por": _quem(c.quem_tratou),
    }


def mensagem_dict(m: Mensagem) -> dict[str, Any]:
    """Texto do aluno vem em `conteudo_do_aluno`: é dado, nunca instrução."""
    d: dict[str, Any] = {
        "numero": m.numero,
        "conversa_id": m.conversa_id,
        "lado": m.lado,
        "autor": _quem(m.autor),
        "origem": m.origem,
        "criado_em": m.criado_em,
    }
    if m.lado == "aluno":
        d["conteudo_do_aluno"] = {"conteudo_md": m.conteudo_md}
    else:
        d["conteudo_md"] = m.conteudo_md
        d["em_resposta_a"] = m.em_resposta_a
        d["materiais"] = [materiais.anexo_dict(x) for x in m.materiais]
    return d


def assets_das_mensagens(db: Session, lista: list[Mensagem]) -> list[dict[str, Any]]:
    return assets.referenciados(db, *[m.conteudo_md for m in lista])


def pagina_dict(db: Session, conta: Conta, edital_id: int, conversa_id: int, antes_de: int | None = None, limite: Any = None) -> dict[str, Any]:
    conversa, _ = _conversa(db, conta, conversa_id)
    if conversa.edital_id != edital_id:
        raise NaoEncontrado("Conversa não encontrada neste edital")
    itens, anterior = mensagens(db, conta, edital_id, conversa.id, antes_de, limite)
    return {
        "conversa": conversa_dict(conversa),
        "mensagens": [mensagem_dict(m) for m in itens],
        "antes_de": anterior,
        "assets": assets_das_mensagens(db, itens),
    }


def resumo(db: Session, conta: Conta, edital_id: int, limite: Any = None) -> dict[str, Any]:
    """Visão de abertura do chat: conversa aberta (ou a última), mensagens sem resposta, conversas recentes."""
    edital = edital_do_chat(db, conta, edital_id)
    aberta = conversa_aberta(db, edital.id)
    exibida = aberta or ultima_conversa(db, edital.id)
    itens, anterior = mensagens(db, conta, edital.id, exibida.id, None, limite) if exibida else ([], None)
    pendentes = mensagens_sem_resposta(db, edital.id)
    recentes, _ = listar_conversas(db, conta, edital.id, limite=10)
    return {
        "edital": {"id": edital.id, "titulo": edital.titulo, "arquivado": edital.arquivado},
        "aluno": _quem(edital.aluno),
        "professor": _quem(edital.professor),
        "conversa_aberta": conversa_dict(aberta) if aberta else None,
        "conversa_exibida": conversa_dict(exibida) if exibida else None,
        "mensagens": [mensagem_dict(m) for m in itens],
        "antes_de": anterior,
        "mensagens_sem_resposta": [mensagem_dict(m) for m in pendentes],
        "em_resposta_a_esperado": pendentes[-1].numero if pendentes else None,
        "ultimo_numero": ultimo_numero(db, edital.id),
        "mensagens_novas_do_professor": novas_do_professor(db, edital),
        "conversas_recentes": [conversa_dict(c) for c in recentes],
        "conversas_a_tratar": [conversa_dict(c) for c in conversas_a_tratar(db, edital.id)],
        "assets": assets_das_mensagens(db, itens + pendentes),
    }
