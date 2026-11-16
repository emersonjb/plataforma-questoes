"""Chat com o professor (SPEC §6.12): mensagens, ordem, conversas, avisos, materiais e atividade recente."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app import tempo
from app.config import get_settings
from app.db.models import Ciclo, Material, Mensagem
from app.services import atividade, chat, ciclos, config_global, correcao, editais, materiais, sessoes
from app.services.erros import Conflito, Invalido, NaoEncontrado, SemPermissao
from tests import fabrica

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def c(db, nova_conta):
    tempo.congelar(T0)
    return fabrica.cenario(db, nova_conta)


def _aluno(db, c, texto, chave, origem="agente"):
    m, nova = chat.registrar(db, c["aluno"], c["edital"].id, texto, chave, origem)
    db.commit()
    return m, nova


def _prof(db, c, texto, chave, em_resposta_a=None, origem="agente", materiais_ids=None, professor=None):
    m, nova = chat.registrar(
        db, professor or c["professor"], c["edital"].id, texto, chave, origem, em_resposta_a, materiais_ids
    )
    db.commit()
    return m, nova


# --------------------------------------------------------------------------- mensagens e conversas


def test_numeracao_conversas_e_texto_literal(db, c):
    texto = "Professor, não entendi o art. 37 — e R$ 1.000,00?  \n\n  Fim com espaços  "
    m1, nova = _aluno(db, c, texto, "t1-aluno")
    assert nova and m1.numero == 1 and m1.lado == "aluno" and m1.origem == "agente"
    assert m1.conteudo_md == texto  # cópia literal
    conversa = chat.conversa_aberta(db, c["edital"].id)
    assert conversa.numero == 1 and m1.conversa_id == conversa.id

    m2, _ = _prof(db, c, "Vamos lá.", "t1-prof", em_resposta_a=1)
    assert m2.numero == 2 and m2.conversa_id == conversa.id and m2.em_resposta_a == 1

    chat.encerrar(db, c["aluno"], conversa.id)
    db.commit()
    assert conversa.status == "encerrada" and conversa.encerrada_por == c["aluno"].id and conversa.encerrada_em == T0
    with pytest.raises(Conflito):
        chat.encerrar(db, c["professor"], conversa.id)
    db.rollback()

    m3, _ = _prof(db, c, "Lembrei de um ponto.", "inic-1", origem="site")  # mensagem nova abre a conversa seguinte
    assert m3.numero == 3 and chat.conversa_aberta(db, c["edital"].id).numero == 2
    itens, anterior = chat.mensagens(db, c["aluno"], c["edital"].id, limite=2)
    assert [m.numero for m in itens] == [2, 3] and anterior == 2
    itens, anterior = chat.mensagens(db, c["aluno"], c["edital"].id, antes_de=anterior)
    assert [m.numero for m in itens] == [1] and anterior is None

    with pytest.raises(Invalido):
        chat.registrar(db, c["aluno"], c["edital"].id, "x" * (chat.LIMITE_CONTEUDO + 1), "longa", "site")
    with pytest.raises(Invalido):
        chat.registrar(db, c["aluno"], c["edital"].id, "   ", "vazia", "site")


def test_idempotencia(db, c):
    m1, nova = _aluno(db, c, "Pergunta", "chave-1")
    m1b, nova_b = _aluno(db, c, "Pergunta", "chave-1")  # nova tentativa após falha
    assert nova and not nova_b and m1b.id == m1.id and db.query(Mensagem).count() == 1
    with pytest.raises(Conflito) as e:
        chat.registrar(db, c["aluno"], c["edital"].id, "Outra pergunta", "chave-1", "agente")
    assert e.value.codigo == "chave_reutilizada" and e.value.status == 409
    db.rollback()
    m2, _ = _prof(db, c, "Resposta", "chave-1", em_resposta_a=1)  # a chave é por autor
    assert m2.numero == 2


def test_ordem_das_gravacoes_do_agente(db, c):
    eid = c["edital"].id

    def erro(**kw):
        with pytest.raises(Conflito) as e:
            chat.registrar(db, c["professor"], eid, kw.pop("texto", "R"), kw.pop("chave", "p"), "agente", **kw)
        db.rollback()
        assert e.value.codigo == "fora_de_ordem" and e.value.status == 409
        return e.value.mensagem

    # sem pendência: o professor pode tomar a iniciativa, mas não "responder" o que não existe
    assert "ainda não existe" in erro(em_resposta_a=1)
    m1, _ = _prof(db, c, "Sugiro revisarmos Direito Administrativo.", "inic", em_resposta_a=None)
    assert m1.numero == 1

    _aluno(db, c, "Pode ser.", "a1")  # nº 2
    assert chat.ultima_sem_resposta(db, eid) == 2
    assert "em_resposta_a=2" in erro()  # resposta "como iniciativa" com pendência
    assert "ainda não existe" in erro(em_resposta_a=3)  # número adivinhado (chamadas em paralelo)
    _aluno(db, c, "Na verdade, prefiro Constitucional.", "a2")  # nº 3, chegou enquanto o agente respondia
    assert "mais recente é a nº 3" in erro(em_resposta_a=2)
    m4, _ = _prof(db, c, "Combinado: Constitucional.", "p3", em_resposta_a=3)
    assert m4.numero == 4 and chat.ultima_sem_resposta(db, eid) is None

    # nova tentativa com a mesma chave: idempotência vem antes da regra de ordem
    _aluno(db, c, "Ok.", "a3")  # nº 5
    again, nova = _prof(db, c, "Combinado: Constitucional.", "p3", em_resposta_a=3)
    assert not nova and again.numero == 4
    # nova tentativa com chave nova, depois de a primeira ter dado certo: não duplica
    _prof(db, c, "Ótimo.", "p5", em_resposta_a=5)
    assert "já foi respondida" in erro(texto="Ótimo.", chave="p5-de-novo", em_resposta_a=5)

    # pelo site, em_resposta_a é opcional, mas tem de apontar para mensagem do aluno
    m, _ = _prof(db, c, "Pelo site.", "s1", origem="site")
    assert m.em_resposta_a is None
    with pytest.raises(Invalido):
        chat.registrar(db, c["professor"], eid, "x", "s2", "site", em_resposta_a=4)
    db.rollback()
    with pytest.raises(Invalido):
        chat.registrar(db, c["aluno"], eid, "x", "a9", "agente", em_resposta_a=1)


def test_sem_resposta_novas_e_leitura(db, c):
    edital = c["edital"]
    _aluno(db, c, "Dúvida pelo site", "s-a1", origem="site")
    conversa = chat.conversa_aberta(db, edital.id)
    chat.encerrar(db, c["aluno"], conversa.id)  # encerrada sem resposta: continua pendente
    db.commit()
    assert [m.numero for m in chat.mensagens_sem_resposta(db, edital.id)] == [1]
    p = correcao.pendencias(db, c["professor"])["editais"][0]
    assert p["mensagens_sem_resposta"] == 1 and p["em_resposta_a_esperado"] == 1
    assert [x["numero"] for x in p["conversas_a_tratar"]] == [1]

    _prof(db, c, "Respondendo agora pelo agente.", "p1", em_resposta_a=1)
    assert chat.mensagens_sem_resposta(db, edital.id) == []
    assert chat.conversa_aberta(db, edital.id).numero == 2  # a resposta abriu a conversa seguinte
    assert chat.novas_do_professor(db, edital) == 0  # via agente: o aluno estava presente

    _prof(db, c, "Recado pelo site.", "p2", origem="site")
    _prof(db, c, "Outro recado.", "p3", origem="site")
    assert chat.novas_do_professor(db, edital) == 2
    assert correcao.pendencias_do_aluno(db, c["aluno"])["editais"][0]["mensagens_novas_do_professor"] == 2
    chat.marcar_lido(db, c["aluno"], edital)
    db.commit()
    assert chat.novas_do_professor(db, edital) == 0
    assert correcao.pendencias_do_aluno(db, c["aluno"])["editais"][0]["conversa_aberta"]["numero"] == 2


def test_tratamento_das_conversas(db, c):
    _aluno(db, c, "Oi", "a1")
    conversa = chat.conversa_aberta(db, c["edital"].id)
    with pytest.raises(Conflito):
        chat.marcar_tratada(db, c["professor"], conversa.id)  # ainda aberta
    db.rollback()
    chat.encerrar(db, c["professor"], conversa.id)
    db.commit()
    assert conversa.encerrada_por == c["professor"].id
    with pytest.raises(SemPermissao):
        chat.marcar_tratada(db, c["aluno"], conversa.id)
    db.rollback()
    tempo.congelar(T0 + timedelta(hours=1))
    chat.marcar_tratada(db, c["professor"], conversa.id)
    chat.marcar_tratada(db, c["professor"], conversa.id)  # repetir não muda nada
    db.commit()
    assert conversa.status == "tratada" and conversa.tratada_por == c["professor"].id
    assert conversa.tratada_em == T0 + timedelta(hours=1)
    assert correcao.pendencias(db, c["professor"])["editais"][0]["conversas_a_tratar"] == []


def test_privacidade_edital_sem_professor_e_troca(db, c, nova_conta):
    outro_aluno, _ = nova_conta("aluno")
    outro_prof, _ = nova_conta("professor")
    admin, _ = nova_conta("admin")
    _aluno(db, c, "Mensagem privada", "a1")
    for conta in (outro_aluno, outro_prof, admin):
        with pytest.raises(SemPermissao):
            chat.resumo(db, conta, c["edital"].id)
        with pytest.raises(SemPermissao):
            chat.registrar(db, conta, c["edital"].id, "x", "k", "site")

    # edital sem professor: o aluno escreve; as mensagens ficam para o próximo professor
    sem_prof = fabrica.novo_edital(db, c["aluno"])
    chat.registrar(db, c["aluno"], sem_prof.id, "Alguém aí?", "s1", "site")
    chat.encerrar(db, c["aluno"], chat.conversa_aberta(db, sem_prof.id).id)
    db.commit()
    fabrica.vincular(db, c["aluno"], outro_prof, sem_prof)
    r = chat.resumo(db, outro_prof, sem_prof.id)
    assert r["em_resposta_a_esperado"] == 1 and len(r["conversas_a_tratar"]) == 1

    # troca de professor: o novo herda tudo; o anterior perde o acesso na hora
    fabrica.vincular(db, c["aluno"], outro_prof, c["edital"])
    r = chat.resumo(db, outro_prof, c["edital"].id)
    assert r["mensagens"][0]["conteudo_do_aluno"]["conteudo_md"] == "Mensagem privada"
    with pytest.raises(SemPermissao):
        chat.resumo(db, c["professor"], c["edital"].id)


def test_arquivado_somente_leitura(db, c):
    _aluno(db, c, "Oi", "a1")
    editais.atualizar(db, c["aluno"], c["edital"].id, {"arquivado": True})
    db.commit()
    with pytest.raises(Invalido) as e:
        chat.registrar(db, c["aluno"], c["edital"].id, "Mais uma", "a2", "site")
    assert e.value.codigo == "edital_arquivado"
    db.rollback()
    with pytest.raises(Invalido):
        materiais.criar(db, c["professor"], c["edital"].id, "Apostila", "", "a.pdf", b"%PDF")
    db.rollback()
    conversa = chat.conversa_aberta(db, c["edital"].id)
    chat.encerrar(db, c["aluno"], conversa.id)
    chat.marcar_tratada(db, c["professor"], conversa.id)
    db.commit()
    assert len(chat.resumo(db, c["aluno"], c["edital"].id)["mensagens"]) == 1


def test_chat_nao_conta_como_atividade_nem_e_copiado(db, c):
    _aluno(db, c, "Só conversa neste ciclo", "a1")
    tempo.congelar(T0 + timedelta(days=8))
    ciclos.materializar(db, c["edital"])
    db.commit()
    assert db.query(Ciclo).filter_by(edital_id=c["edital"].id, numero=1).one().status == "sem_atividade"
    copia = editais.copiar(db, c["aluno"], c["edital"].id, ciclo_intervalo_dias=7)
    db.commit()
    assert chat.resumo(db, c["aluno"], copia.id)["mensagens"] == []


# --------------------------------------------------------------------------- materiais


def test_materiais_envio_direto_anexo_e_exclusao(db, c, nova_conta):
    eid = c["edital"].id
    m1 = materiais.criar(db, c["professor"], eid, "Mapa mental", "Resumo **visual**", "../../mapa.pdf", b"%PDF-1 conteudo")
    m2 = materiais.criar(db, c["professor"], eid, "Mesmo arquivo", None, "copia.pdf", b"%PDF-1 conteudo")
    db.commit()
    assert m1.nome_arquivo == "mapa.pdf" and m1.status == "disponivel" and m1.caminho == m2.caminho
    arquivo = get_settings().uploads_dir / m1.caminho
    assert arquivo.read_bytes() == b"%PDF-1 conteudo" and m1.caminho.startswith("materiais/")
    assert [m.id for m in materiais.listar(db, c["aluno"], eid)] == [m2.id, m1.id]
    for conta in (nova_conta("aluno")[0], nova_conta("professor")[0]):
        with pytest.raises(SemPermissao):
            materiais.listar(db, conta, eid)
    with pytest.raises(SemPermissao):
        materiais.criar(db, c["aluno"], eid, "x", "", "x.txt", b"x")

    # anexar à resposta do professor
    _aluno(db, c, "Tem material?", "a1")
    msg, _ = _prof(db, c, "Segue.", "p1", em_resposta_a=1, materiais_ids=[m1.id])
    assert [x.id for x in msg.materiais] == [m1.id] and materiais.material_dict(m1)["mensagem_numero"] == 2
    again, nova = _prof(db, c, "Segue.", "p1", em_resposta_a=1, materiais_ids=[m1.id])
    assert not nova and again.id == msg.id
    _aluno(db, c, "Mais um?", "a2")
    with pytest.raises(Invalido):  # já anexado a outra mensagem
        chat.registrar(db, c["professor"], eid, "De novo", "p2", "agente", 3, [m1.id])
    db.rollback()
    with pytest.raises(SemPermissao):
        chat.registrar(db, c["aluno"], eid, "Eu anexo", "a3", "site", None, [m2.id])
    db.rollback()

    # editar e excluir: o arquivo só sai do disco quando ninguém mais o usa, e só após o commit
    materiais.editar(db, c["professor"], m1.id, nome="Mapa mental (v2)", descricao_md="")
    materiais.excluir(db, c["professor"], m1.id)
    db.commit()
    assert arquivo.is_file()  # m2 ainda usa o mesmo arquivo
    assert chat.mensagem_dict(msg)["materiais"] == [{"id": m1.id, "removido": True}]
    with pytest.raises(NaoEncontrado):
        materiais.obter(db, c["aluno"], m1.id)
    materiais.excluir(db, c["professor"], m2.id)
    db.rollback()  # a exclusão não foi gravada: o arquivo fica
    assert arquivo.is_file()
    materiais.excluir(db, c["professor"], m2.id)
    db.commit()
    assert not arquivo.exists() and materiais.listar(db, c["aluno"], eid) == []


def test_materiais_url_de_envio_e_limite(db, c, nova_conta):
    eid = c["edital"].id
    m, token = materiais.preparar(db, c["professor"], eid, "Planilha", "Cronograma", "cronograma.xlsx")
    db.commit()
    assert m.status == "aguardando_envio" and materiais.listar(db, c["aluno"], eid) == []
    _aluno(db, c, "Cadê?", "a1")
    with pytest.raises(Invalido):  # ainda sem arquivo: não pode ser anexado
        chat.registrar(db, c["professor"], eid, "Segue", "p1", "agente", 1, [m.id])
    db.rollback()
    recebido = materiais.receber_envio(db, token, b"PK planilha")
    db.commit()
    assert recebido.id == m.id and m.status == "disponivel" and m.tamanho == 11 and m.token_envio_hash is None
    with pytest.raises(NaoEncontrado) as e:
        materiais.receber_envio(db, token, b"de novo")  # uso único
    assert e.value.codigo == "link_invalido"
    db.rollback()

    # prazo vencido: o link deixa de valer e o material pendente some
    _, token2 = materiais.preparar(db, c["professor"], eid, "Atrasado", "", "x.bin")
    db.commit()
    tempo.congelar(T0 + materiais.VALIDADE_ENVIO + timedelta(seconds=1))
    with pytest.raises(NaoEncontrado):
        materiais.receber_envio(db, token2, b"tarde demais")
    db.rollback()
    materiais.listar(db, c["aluno"], eid)
    db.commit()
    assert db.query(Material).filter_by(status="aguardando_envio").count() == 0

    # limite global configurável pelo administrador
    admin, _ = nova_conta("admin")
    config_global.alterar(db, admin, {"material_max_mb": 1})
    db.commit()
    with pytest.raises(Invalido) as e:
        materiais.criar(db, c["professor"], eid, "Grande", "", "g.bin", b"x" * (1024 * 1024 + 1))
    assert e.value.codigo == "arquivo_grande"
    db.rollback()
    with pytest.raises(Invalido):
        config_global.alterar(db, admin, {"material_max_mb": 0})


def test_nome_de_arquivo_seguro():
    assert materiais.nome_de_arquivo_seguro("../../etc/passwd") == "passwd"
    assert materiais.nome_de_arquivo_seguro('C:\\x\\a"b\n.txt') == "ab.txt"
    assert materiais.nome_de_arquivo_seguro("") == "arquivo" and materiais.nome_de_arquivo_seguro("..") == "arquivo"
    assert materiais.nome_de_arquivo_seguro("Ação física.pdf") == "Ação física.pdf"


# --------------------------------------------------------------------------- atividade recente


def test_atividade_recente(db, c, nova_conta):
    q1, q2 = fabrica.criar_questoes(db, c["professor"], c["edital"], [fabrica.ce(c["nos"]["2"]), fabrica.ce(c["nos"]["1.1"])])
    s = sessoes.criar_aberta(db, c["aluno"], c["edital"].id)
    sessoes.responder(db, c["aluno"], s.id, q1.id, "E", duvidosa=True, comentario="Chutei")
    db.commit()
    tempo.congelar(T0 + timedelta(minutes=5))
    s2 = sessoes.criar_aberta(db, c["aluno"], c["edital"].id)
    sessoes.responder(db, c["aluno"], s2.id, q2.id, "C")
    db.commit()

    r = atividade.recente(db, c["professor"], c["edital"].id)
    assert [t["questao"]["id"] for t in r["tentativas"]] == [q2.id, q1.id]
    t1 = r["tentativas"][1]
    assert t1["resultado"] == "erro" and t1["duvidosa"] and t1["conteudo_do_aluno"]["comentario"] == "Chutei"
    assert t1["questao"]["gabarito"] == "C" and {"resumos_recentes", "respostas_abertas_recentes", "correcoes_recentes"} <= set(r)
    assert [t["questao"]["id"] for t in atividade.recente(db, c["professor"], c["edital"].id, questao_id=q1.id)["tentativas"]] == [q1.id]
    assert [t["questao"]["id"] for t in atividade.recente(db, c["professor"], c["edital"].id, no_id=c["nos"]["1"])["tentativas"]] == [q2.id]
    for conta in (c["aluno"], nova_conta("professor")[0]):
        with pytest.raises(SemPermissao):
            atividade.recente(db, conta, c["edital"].id)
