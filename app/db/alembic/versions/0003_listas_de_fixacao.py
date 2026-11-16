"""listas de fixação (SPEC §6.13)

Só cria tabelas novas (lista_fixacao, lista_fixacao_questao, execucao_lista) e seus índices.
Nenhuma tabela existente é alterada, recriada ou lida: os dados atuais ficam intactos.
O novo tipo de sessão (`fixacao`) é só um valor novo na coluna de texto `sessao.tipo`.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-16 14:05:39.771273
"""
from alembic import op
import sqlalchemy as sa
import app.db.models


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('lista_fixacao',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('criado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('edital_id', sa.Integer(), nullable=False),
    sa.Column('professor_id', sa.Integer(), nullable=False),
    sa.Column('titulo', sa.String(length=255), nullable=False),
    sa.Column('descricao_md', sa.Text(), nullable=False),
    sa.Column('correcao_id', sa.Integer(), nullable=True),
    sa.Column('arquivada', sa.Boolean(), nullable=False),
    sa.Column('arquivada_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('atualizado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['correcao_id'], ['correcao.id'], name=op.f('fk_lista_fixacao_correcao_id_correcao')),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_lista_fixacao_edital_id_edital')),
    sa.ForeignKeyConstraint(['professor_id'], ['conta.id'], name=op.f('fk_lista_fixacao_professor_id_conta')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lista_fixacao'))
    )
    op.create_index(op.f('ix_lista_fixacao_correcao_id'), 'lista_fixacao', ['correcao_id'], unique=False)
    op.create_index(op.f('ix_lista_fixacao_edital_id'), 'lista_fixacao', ['edital_id'], unique=False)

    op.create_table('execucao_lista',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('criado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('lista_id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('liberada_por', sa.Integer(), nullable=False),
    sa.Column('sessao_id', sa.Integer(), nullable=True),
    sa.Column('iniciada_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('concluida_em', app.db.models.UTCDateTime(), nullable=True),
    sa.ForeignKeyConstraint(['liberada_por'], ['conta.id'], name=op.f('fk_execucao_lista_liberada_por_conta')),
    sa.ForeignKeyConstraint(['lista_id'], ['lista_fixacao.id'], name=op.f('fk_execucao_lista_lista_id_lista_fixacao')),
    sa.ForeignKeyConstraint(['sessao_id'], ['sessao.id'], name=op.f('fk_execucao_lista_sessao_id_sessao')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_execucao_lista')),
    sa.UniqueConstraint('lista_id', 'numero', name='uq_execucao_lista_numero')
    )
    op.create_index(op.f('ix_execucao_lista_lista_id'), 'execucao_lista', ['lista_id'], unique=False)
    op.create_index(op.f('ix_execucao_lista_sessao_id'), 'execucao_lista', ['sessao_id'], unique=False)
    # No máximo uma execução pendente por lista.
    op.create_index('uq_execucao_lista_pendente', 'execucao_lista', ['lista_id'], unique=True,
                    sqlite_where=sa.text("status IN ('disponivel', 'em_andamento')"))

    op.create_table('lista_fixacao_questao',
    sa.Column('lista_id', sa.Integer(), nullable=False),
    sa.Column('questao_id', sa.Integer(), nullable=False),
    sa.Column('ordem', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['lista_id'], ['lista_fixacao.id'], name=op.f('fk_lista_fixacao_questao_lista_id_lista_fixacao')),
    sa.ForeignKeyConstraint(['questao_id'], ['questao.id'], name=op.f('fk_lista_fixacao_questao_questao_id_questao')),
    sa.PrimaryKeyConstraint('lista_id', 'questao_id', name=op.f('pk_lista_fixacao_questao'))
    )
    op.create_index(op.f('ix_lista_fixacao_questao_questao_id'), 'lista_fixacao_questao', ['questao_id'], unique=False)


def downgrade() -> None:
    # Remove só as tabelas desta migração (e, com elas, seus índices). Sessões do tipo `fixacao`
    # continuam como sessões comuns; as tentativas continuam valendo.
    op.drop_table('lista_fixacao_questao')
    op.drop_table('execucao_lista')
    op.drop_table('lista_fixacao')
