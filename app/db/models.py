"""Modelos SQLAlchemy (SPEC §5)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.tempo import agora


class UTCDateTime(TypeDecorator):
    """Guarda UTC sem tzinfo (SQLite) e devolve datetime com tzinfo UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect):
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON, datetime: UTCDateTime}


def _pk() -> Mapped[int]:
    return mapped_column(Integer, primary_key=True)


def _criado() -> Mapped[datetime]:
    return mapped_column(UTCDateTime, default=agora)


def _fk(alvo: str, **kw) -> Mapped[int]:
    return mapped_column(ForeignKey(alvo), **kw)


# --------------------------------------------------------------------------- contas


class Conta(Base):
    __tablename__ = "conta"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    papel: Mapped[str] = mapped_column(String(16))  # aluno | professor | admin
    login: Mapped[str] = mapped_column(String(64), unique=True)
    nome_exibicao: Mapped[str] = mapped_column(String(120))
    senha_hash: Mapped[str | None] = mapped_column(String(255))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)


class TokenApi(Base):
    __tablename__ = "token_api"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    conta_id: Mapped[int] = _fk("conta.id", index=True)
    nome: Mapped[str] = mapped_column(String(120))
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefixo: Mapped[str] = mapped_column(String(16))
    ultimo_uso_em: Mapped[datetime | None]
    revogado_em: Mapped[datetime | None]

    conta: Mapped[Conta] = relationship()


class Convite(Base):
    __tablename__ = "convite"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    codigo_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefixo: Mapped[str] = mapped_column(String(16))
    criado_por: Mapped[int] = _fk("conta.id")
    expira_em: Mapped[datetime | None]
    usado_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    usado_em: Mapped[datetime | None]


class ConfigGlobal(Base):
    __tablename__ = "config_global"
    chave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor: Mapped[Any] = mapped_column(JSON)


# --------------------------------------------------------------------------- editais


class Edital(Base):
    __tablename__ = "edital"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    titulo: Mapped[str] = mapped_column(String(255))
    orgao: Mapped[str | None] = mapped_column(String(255))
    cargo: Mapped[str | None] = mapped_column(String(255))
    banca: Mapped[str | None] = mapped_column(String(255))
    ano: Mapped[int | None]
    descricao_md: Mapped[str] = mapped_column(Text, default="")
    texto_original_md: Mapped[str] = mapped_column(Text, default="")
    observacoes_aluno_md: Mapped[str] = mapped_column(Text, default="")
    formato_prova: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    professor_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"), index=True)
    ciclo_intervalo_dias: Mapped[int] = mapped_column(Integer, default=7)
    pct_revisao_em_sessao: Mapped[int] = mapped_column(Integer, default=30)
    limiar_acerto_discursiva: Mapped[int] = mapped_column(Integer, default=60)
    regras_simulado: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    copiado_de_edital_id: Mapped[int | None] = mapped_column(ForeignKey("edital.id"))
    arquivado: Mapped[bool] = mapped_column(Boolean, default=False)
    # Controle de tempo (§6.14): a opção só decide o que aparece; o tempo é medido sempre.
    controle_tempo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    tempo_alvo_s: Mapped[int | None]  # nulo = derivado das regras do simulado (§6.14.1)

    aluno: Mapped[Conta] = relationship(foreign_keys=[aluno_id])
    professor: Mapped[Conta | None] = relationship(foreign_keys=[professor_id])
    nos: Mapped[list[NoEdital]] = relationship(
        back_populates="edital", cascade="all, delete-orphan", order_by="NoEdital.ordem"
    )


class NoEdital(Base):
    __tablename__ = "no_edital"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    pai_id: Mapped[int | None] = mapped_column(ForeignKey("no_edital.id"), index=True)
    codigo: Mapped[str | None] = mapped_column(String(64))
    titulo: Mapped[str] = mapped_column(String(500))
    descricao_md: Mapped[str] = mapped_column(Text, default="")
    ordem: Mapped[int] = mapped_column(Integer, default=0)
    qtd_questoes_prova: Mapped[float | None] = mapped_column(Float)
    peso_pontuacao: Mapped[float | None] = mapped_column(Float)
    excluido: Mapped[bool] = mapped_column(Boolean, default=False)

    edital: Mapped[Edital] = relationship(back_populates="nos")


class PedidoAjuda(Base):
    __tablename__ = "pedido_ajuda"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    professor_id: Mapped[int] = _fk("conta.id", index=True)
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    mensagem: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pendente")
    respondido_em: Mapped[datetime | None]

    aluno: Mapped[Conta] = relationship(foreign_keys=[aluno_id])
    professor: Mapped[Conta] = relationship(foreign_keys=[professor_id])
    edital: Mapped[Edital] = relationship()


# --------------------------------------------------------------------------- questões


class Asset(Base):
    __tablename__ = "asset"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    mime: Mapped[str] = mapped_column(String(64))
    tamanho: Mapped[int]
    caminho: Mapped[str] = mapped_column(String(255))
    enviado_por: Mapped[int] = _fk("conta.id")


class TextoBase(Base):
    __tablename__ = "texto_base"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    titulo: Mapped[str] = mapped_column(String(255), default="")
    conteudo_md: Mapped[str] = mapped_column(Text)


class Questao(Base):
    __tablename__ = "questao"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    tipo: Mapped[str] = mapped_column(String(24))
    enunciado_md: Mapped[str] = mapped_column(Text)
    texto_base_id: Mapped[int | None] = mapped_column(ForeignKey("texto_base.id"))
    alternativas: Mapped[list[Any] | None] = mapped_column(JSON)
    gabarito: Mapped[str | None] = mapped_column(String(8))
    padrao_resposta_md: Mapped[str | None] = mapped_column(Text)
    anulada: Mapped[bool] = mapped_column(Boolean, default=False)
    origem: Mapped[str] = mapped_column(String(24))
    origem_banca: Mapped[str | None] = mapped_column(String(255))
    origem_orgao: Mapped[str | None] = mapped_column(String(255))
    origem_cargo: Mapped[str | None] = mapped_column(String(255))
    origem_ano: Mapped[int | None]
    origem_referencia: Mapped[str | None] = mapped_column(String(255))
    autor_professor_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    copiada_de_questao_id: Mapped[int | None] = mapped_column(ForeignKey("questao.id"))
    atualizado_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora, onupdate=agora)

    edital: Mapped[Edital] = relationship()
    texto_base: Mapped[TextoBase | None] = relationship()
    nos: Mapped[list[NoEdital]] = relationship(secondary="questao_no", order_by="NoEdital.id")


class QuestaoNo(Base):
    __tablename__ = "questao_no"
    questao_id: Mapped[int] = mapped_column(ForeignKey("questao.id"), primary_key=True)
    no_id: Mapped[int] = mapped_column(ForeignKey("no_edital.id"), primary_key=True, index=True)


class QuestaoAlteracao(Base):
    __tablename__ = "questao_alteracao"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    professor_id: Mapped[int] = _fk("conta.id")
    tipo: Mapped[str] = mapped_column(String(24))
    antes: Mapped[Any] = mapped_column(JSON)
    depois: Mapped[Any] = mapped_column(JSON)
    motivo_md: Mapped[str] = mapped_column(Text, default="")
    recurso_id: Mapped[int | None] = mapped_column(ForeignKey("recurso.id"))


# --------------------------------------------------------------------------- estudo


class Sessao(Base):
    __tablename__ = "sessao"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    tipo: Mapped[str] = mapped_column(String(16))  # aberta | erros | simulado
    parametros: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    avisos: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="em_andamento")
    iniciada_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)
    encerrada_em: Mapped[datetime | None]
    prazo_em: Mapped[datetime | None]
    regras_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resultado: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    edital: Mapped[Edital] = relationship()
    itens: Mapped[list[SessaoQuestao]] = relationship(
        back_populates="sessao", cascade="all, delete-orphan", order_by="SessaoQuestao.ordem"
    )


class SessaoQuestao(Base):
    __tablename__ = "sessao_questao"
    __table_args__ = (UniqueConstraint("sessao_id", "questao_id"),)
    id: Mapped[int] = _pk()
    sessao_id: Mapped[int] = _fk("sessao.id", index=True)
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    ordem: Mapped[int]
    motivo_selecao: Mapped[str] = mapped_column(String(24))
    # Simulado: nó da unidade de quota pela qual a questão foi sorteada (§6.4).
    no_id: Mapped[int | None] = mapped_column(ForeignKey("no_edital.id"))
    # Simulado: rascunho salvo progressivamente até o envio final.
    rascunho_resposta: Mapped[str | None] = mapped_column(Text)
    rascunho_duvidosa: Mapped[bool] = mapped_column(Boolean, default=False)
    rascunho_comentario: Mapped[str | None] = mapped_column(Text)
    # Simulado: tempo somado das visitas à questão, copiado para a tentativa no envio (§6.14.2).
    rascunho_tempo_s: Mapped[int | None]

    sessao: Mapped[Sessao] = relationship(back_populates="itens")
    questao: Mapped[Questao] = relationship()


class Tentativa(Base):
    __tablename__ = "tentativa"
    __table_args__ = (
        UniqueConstraint("sessao_id", "questao_id"),
        Index("ix_tentativa_aluno_questao", "aluno_id", "questao_id"),
    )
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id")
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    sessao_id: Mapped[int] = _fk("sessao.id", index=True)
    resposta: Mapped[str] = mapped_column(Text)
    duvidosa: Mapped[bool] = mapped_column(Boolean, default=False)
    comentario_aluno: Mapped[str | None] = mapped_column(Text)
    respondida_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora, index=True)
    tempo_gasto_s: Mapped[int | None]
    resultado: Mapped[str] = mapped_column(String(16))
    nota_discursiva: Mapped[int | None]
    feedback_discursiva_md: Mapped[str | None] = mapped_column(Text)
    correcao_id: Mapped[int | None] = mapped_column(ForeignKey("correcao.id"))
    ciclo_id: Mapped[int | None] = mapped_column(ForeignKey("ciclo.id"), index=True)

    questao: Mapped[Questao] = relationship()
    sessao: Mapped[Sessao] = relationship()


class CartaoRevisao(Base):
    __tablename__ = "cartao_revisao"
    __table_args__ = (UniqueConstraint("aluno_id", "questao_id"),)
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    estado_fsrs: Mapped[dict[str, Any]] = mapped_column(JSON)
    proxima_em: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)

    questao: Mapped[Questao] = relationship()


class Recurso(Base):
    __tablename__ = "recurso"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    tentativa_id: Mapped[int | None] = mapped_column(ForeignKey("tentativa.id"))
    sessao_id: Mapped[int | None] = mapped_column(ForeignKey("sessao.id"))
    texto_md: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="pendente")
    resposta_md: Mapped[str | None] = mapped_column(Text)
    professor_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    respondido_em: Mapped[datetime | None]

    questao: Mapped[Questao] = relationship()
    tentativa: Mapped[Tentativa | None] = relationship()


# --------------------------------------------------------------------------- ciclos e correção


class Ciclo(Base):
    __tablename__ = "ciclo"
    __table_args__ = (UniqueConstraint("edital_id", "numero"),)
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    numero: Mapped[int]
    inicio: Mapped[datetime]
    fim: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(24), default="aberto")

    edital: Mapped[Edital] = relationship()
    correcao: Mapped[Correcao | None] = relationship(back_populates="ciclo", uselist=False)


class Correcao(Base):
    __tablename__ = "correcao"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    ciclo_id: Mapped[int] = _fk("ciclo.id", unique=True)
    professor_id: Mapped[int] = _fk("conta.id")
    status: Mapped[str] = mapped_column(String(16), default="em_elaboracao")
    mensagem_geral_md: Mapped[str] = mapped_column(Text, default="")
    iniciada_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)
    publicada_em: Mapped[datetime | None]
    lida_em: Mapped[datetime | None]

    ciclo: Mapped[Ciclo] = relationship(back_populates="correcao")
    professor: Mapped[Conta] = relationship()
    comentarios: Mapped[list[ComentarioProfessor]] = relationship(
        back_populates="correcao", cascade="all, delete-orphan", order_by="ComentarioProfessor.ordem"
    )
    resumos_professor: Mapped[list[ResumoProfessor]] = relationship(
        back_populates="correcao", cascade="all, delete-orphan", order_by="ResumoProfessor.ordem"
    )


class ComentarioProfessor(Base):
    __tablename__ = "comentario_professor"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    correcao_id: Mapped[int] = _fk("correcao.id", index=True)
    tentativa_id: Mapped[int | None] = mapped_column(ForeignKey("tentativa.id"))
    questao_id: Mapped[int] = _fk("questao.id", index=True)
    categoria: Mapped[str] = mapped_column(String(24))
    ordem: Mapped[int] = mapped_column(Integer, default=0)
    texto_md: Mapped[str] = mapped_column(Text)

    correcao: Mapped[Correcao] = relationship(back_populates="comentarios")
    questao: Mapped[Questao] = relationship()
    tentativa: Mapped[Tentativa | None] = relationship()


class ResumoAluno(Base):
    __tablename__ = "resumo_aluno"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    no_id: Mapped[int | None] = mapped_column(ForeignKey("no_edital.id"))
    titulo: Mapped[str] = mapped_column(String(255))
    conteudo_md: Mapped[str] = mapped_column(Text)
    enviado_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)
    ciclo_id: Mapped[int | None] = mapped_column(ForeignKey("ciclo.id"), index=True)
    nota: Mapped[int | None]
    feedback_md: Mapped[str | None] = mapped_column(Text)
    correcao_id: Mapped[int | None] = mapped_column(ForeignKey("correcao.id"))

    no: Mapped[NoEdital | None] = relationship()


class ResumoProfessor(Base):
    __tablename__ = "resumo_professor"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    correcao_id: Mapped[int] = _fk("correcao.id", index=True)
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    no_id: Mapped[int | None] = mapped_column(ForeignKey("no_edital.id"))
    titulo: Mapped[str] = mapped_column(String(255))
    conteudo_md: Mapped[str] = mapped_column(Text)
    ordem: Mapped[int] = mapped_column(Integer, default=0)

    correcao: Mapped[Correcao] = relationship(back_populates="resumos_professor")
    no: Mapped[NoEdital | None] = relationship()
    perguntas: Mapped[list[PerguntaAberta]] = relationship(
        back_populates="resumo", cascade="all, delete-orphan", order_by="PerguntaAberta.ordem"
    )


class PerguntaAberta(Base):
    __tablename__ = "pergunta_aberta"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    resumo_professor_id: Mapped[int] = _fk("resumo_professor.id", index=True)
    enunciado_md: Mapped[str] = mapped_column(Text)
    ordem: Mapped[int] = mapped_column(Integer, default=0)

    resumo: Mapped[ResumoProfessor] = relationship(back_populates="perguntas")
    resposta: Mapped[RespostaAberta | None] = relationship(back_populates="pergunta", uselist=False)


class RespostaAberta(Base):
    __tablename__ = "resposta_aberta"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    pergunta_id: Mapped[int] = _fk("pergunta_aberta.id", unique=True)
    aluno_id: Mapped[int] = _fk("conta.id", index=True)
    conteudo_md: Mapped[str] = mapped_column(Text)
    respondida_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)
    ciclo_id: Mapped[int | None] = mapped_column(ForeignKey("ciclo.id"), index=True)
    nota: Mapped[int | None]
    feedback_md: Mapped[str | None] = mapped_column(Text)
    correcao_id: Mapped[int | None] = mapped_column(ForeignKey("correcao.id"))

    pergunta: Mapped[PerguntaAberta] = relationship(back_populates="resposta")


# --------------------------------------------------------------------------- fichas


class FichaGeral(Base):
    __tablename__ = "ficha_geral"
    aluno_id: Mapped[int] = mapped_column(ForeignKey("conta.id"), primary_key=True)
    conteudo_md: Mapped[str] = mapped_column(Text, default="")
    versao: Mapped[int] = mapped_column(Integer, default=0)
    atualizada_em: Mapped[datetime | None]
    atualizada_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))


class FichaEdital(Base):
    __tablename__ = "ficha_edital"
    edital_id: Mapped[int] = mapped_column(ForeignKey("edital.id"), primary_key=True)
    conteudo_md: Mapped[str] = mapped_column(Text, default="")
    versao: Mapped[int] = mapped_column(Integer, default=0)
    atualizada_em: Mapped[datetime | None]
    atualizada_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))


class FichaVersao(Base):
    """Texto que uma escrita substituiu, com a versão, a data e o autor que ele tinha (SPEC §6.10.4)."""

    __tablename__ = "ficha_versao"
    __table_args__ = (Index("ix_ficha_versao_chave", "tipo", "aluno_id", "edital_id", "versao"),)
    id: Mapped[int] = _pk()
    tipo: Mapped[str] = mapped_column(String(8))  # geral | edital
    aluno_id: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    edital_id: Mapped[int | None] = mapped_column(ForeignKey("edital.id"))
    versao: Mapped[int] = mapped_column(Integer)
    conteudo_md: Mapped[str] = mapped_column(Text, default="")
    atualizada_em: Mapped[datetime | None]
    atualizada_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    guardada_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)


# --------------------------------------------------------------------------- chat (SPEC §6.12)
# Só tabelas novas: a feature não altera nenhuma tabela existente.


class Conversa(Base):
    __tablename__ = "conversa"
    __table_args__ = (
        UniqueConstraint("edital_id", "numero", name="uq_conversa_edital_numero"),
        # No máximo uma conversa aberta por edital.
        Index("uq_conversa_aberta_por_edital", "edital_id", unique=True, sqlite_where=text("status = 'aberta'")),
    )
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    numero: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), default="aberta")  # aberta | encerrada | tratada
    aberta_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora)
    encerrada_em: Mapped[datetime | None]
    encerrada_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))
    tratada_em: Mapped[datetime | None]
    tratada_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))

    edital: Mapped[Edital] = relationship()
    quem_encerrou: Mapped[Conta | None] = relationship(foreign_keys=[encerrada_por])
    quem_tratou: Mapped[Conta | None] = relationship(foreign_keys=[tratada_por])


class Mensagem(Base):
    __tablename__ = "mensagem"
    __table_args__ = (
        UniqueConstraint("edital_id", "numero", name="uq_mensagem_edital_numero"),
        UniqueConstraint("edital_id", "autor_id", "chave_idempotencia", name="uq_mensagem_chave"),
    )
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id")
    conversa_id: Mapped[int] = _fk("conversa.id", index=True)
    numero: Mapped[int]
    autor_id: Mapped[int] = _fk("conta.id")
    lado: Mapped[str] = mapped_column(String(16))  # aluno | professor
    conteudo_md: Mapped[str] = mapped_column(Text)
    origem: Mapped[str] = mapped_column(String(16))  # site | agente
    chave_idempotencia: Mapped[str] = mapped_column(String(100))
    em_resposta_a: Mapped[int | None]  # número da mensagem do aluno respondida

    autor: Mapped[Conta] = relationship()
    conversa: Mapped[Conversa] = relationship()
    materiais: Mapped[list[Material]] = relationship(back_populates="mensagem", order_by="Material.id")


class Material(Base):
    __tablename__ = "material"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    professor_id: Mapped[int] = _fk("conta.id")
    mensagem_id: Mapped[int | None] = mapped_column(ForeignKey("mensagem.id"), index=True)
    nome: Mapped[str] = mapped_column(String(255))
    descricao_md: Mapped[str] = mapped_column(Text, default="")
    nome_arquivo: Mapped[str] = mapped_column(String(255))
    tamanho: Mapped[int | None]
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    caminho: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(24), default="aguardando_envio")  # aguardando_envio | disponivel
    token_envio_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    envio_expira_em: Mapped[datetime | None]
    atualizado_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora, onupdate=agora)
    removido_em: Mapped[datetime | None]
    removido_por: Mapped[int | None] = mapped_column(ForeignKey("conta.id"))

    professor: Mapped[Conta] = relationship(foreign_keys=[professor_id])
    mensagem: Mapped[Mensagem | None] = relationship(back_populates="materiais")


class LeituraChat(Base):
    __tablename__ = "leitura_chat"
    edital_id: Mapped[int] = mapped_column(ForeignKey("edital.id"), primary_key=True)
    conta_id: Mapped[int] = mapped_column(ForeignKey("conta.id"), primary_key=True)
    ultimo_numero_lido: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- listas de fixação (SPEC §6.13)
# Só tabelas novas: a feature não altera nenhuma tabela existente (`sessao.tipo` ganha o valor `fixacao`).


class ListaFixacao(Base):
    __tablename__ = "lista_fixacao"
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    edital_id: Mapped[int] = _fk("edital.id", index=True)
    professor_id: Mapped[int] = _fk("conta.id")
    titulo: Mapped[str] = mapped_column(String(255))
    descricao_md: Mapped[str] = mapped_column(Text, default="")
    correcao_id: Mapped[int | None] = mapped_column(ForeignKey("correcao.id"), index=True)  # nulo: lista livre
    arquivada: Mapped[bool] = mapped_column(Boolean, default=False)
    arquivada_em: Mapped[datetime | None]
    atualizado_em: Mapped[datetime] = mapped_column(UTCDateTime, default=agora, onupdate=agora)

    edital: Mapped[Edital] = relationship()
    correcao: Mapped[Correcao | None] = relationship()
    itens: Mapped[list[ListaFixacaoQuestao]] = relationship(
        back_populates="lista", cascade="all, delete-orphan", order_by="ListaFixacaoQuestao.ordem"
    )
    execucoes: Mapped[list[ExecucaoLista]] = relationship(
        back_populates="lista", cascade="all, delete-orphan", order_by="ExecucaoLista.numero"
    )


class ListaFixacaoQuestao(Base):
    __tablename__ = "lista_fixacao_questao"
    lista_id: Mapped[int] = mapped_column(ForeignKey("lista_fixacao.id"), primary_key=True)
    questao_id: Mapped[int] = mapped_column(ForeignKey("questao.id"), primary_key=True, index=True)
    ordem: Mapped[int]

    lista: Mapped[ListaFixacao] = relationship(back_populates="itens")
    questao: Mapped[Questao] = relationship()


class ExecucaoLista(Base):
    __tablename__ = "execucao_lista"
    __table_args__ = (
        UniqueConstraint("lista_id", "numero", name="uq_execucao_lista_numero"),
        # No máximo uma execução pendente por lista.
        Index(
            "uq_execucao_lista_pendente",
            "lista_id",
            unique=True,
            sqlite_where=text("status IN ('disponivel', 'em_andamento')"),
        ),
    )
    id: Mapped[int] = _pk()
    criado_em: Mapped[datetime] = _criado()
    lista_id: Mapped[int] = _fk("lista_fixacao.id", index=True)
    numero: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), default="disponivel")  # disponivel | em_andamento | concluida | interrompida
    liberada_por: Mapped[int] = _fk("conta.id")
    sessao_id: Mapped[int | None] = mapped_column(ForeignKey("sessao.id"), index=True)
    iniciada_em: Mapped[datetime | None]
    concluida_em: Mapped[datetime | None]

    lista: Mapped[ListaFixacao] = relationship(back_populates="execucoes")
    sessao: Mapped[Sessao | None] = relationship()
