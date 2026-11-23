"""histórico das fichas (SPEC §6.10.4)

Só cria a tabela nova `ficha_versao` e seu índice. Nenhuma tabela existente é alterada,
recriada ou lida: as fichas atuais ficam intactas, e o histórico começa na primeira escrita.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-23 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
import app.db.models


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('ficha_versao',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.String(length=8), nullable=False),
    sa.Column('aluno_id', sa.Integer(), nullable=True),
    sa.Column('edital_id', sa.Integer(), nullable=True),
    sa.Column('versao', sa.Integer(), nullable=False),
    sa.Column('conteudo_md', sa.Text(), nullable=False),
    sa.Column('atualizada_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('atualizada_por', sa.Integer(), nullable=True),
    sa.Column('guardada_em', app.db.models.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['aluno_id'], ['conta.id'], name=op.f('fk_ficha_versao_aluno_id_conta')),
    sa.ForeignKeyConstraint(['atualizada_por'], ['conta.id'], name=op.f('fk_ficha_versao_atualizada_por_conta')),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_ficha_versao_edital_id_edital')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ficha_versao'))
    )
    op.create_index('ix_ficha_versao_chave', 'ficha_versao', ['tipo', 'aluno_id', 'edital_id', 'versao'], unique=False)


def downgrade() -> None:
    # Remove só a tabela desta migração (e, com ela, seu índice). As fichas continuam como estão.
    op.drop_table('ficha_versao')
