"""chat com o professor (SPEC §6.12)

Só cria tabelas novas (conversa, mensagem, material, leitura_chat) e seus índices.
Nenhuma tabela existente é alterada, recriada ou lida: os dados atuais ficam intactos.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-16 12:23:45.817184
"""
from alembic import op
import sqlalchemy as sa
import app.db.models


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('conversa',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('criado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('edital_id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('aberta_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('encerrada_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('encerrada_por', sa.Integer(), nullable=True),
    sa.Column('tratada_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('tratada_por', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_conversa_edital_id_edital')),
    sa.ForeignKeyConstraint(['encerrada_por'], ['conta.id'], name=op.f('fk_conversa_encerrada_por_conta')),
    sa.ForeignKeyConstraint(['tratada_por'], ['conta.id'], name=op.f('fk_conversa_tratada_por_conta')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_conversa')),
    sa.UniqueConstraint('edital_id', 'numero', name='uq_conversa_edital_numero')
    )
    op.create_index(op.f('ix_conversa_edital_id'), 'conversa', ['edital_id'], unique=False)
    # No máximo uma conversa aberta por edital.
    op.create_index('uq_conversa_aberta_por_edital', 'conversa', ['edital_id'], unique=True,
                    sqlite_where=sa.text("status = 'aberta'"))

    op.create_table('leitura_chat',
    sa.Column('edital_id', sa.Integer(), nullable=False),
    sa.Column('conta_id', sa.Integer(), nullable=False),
    sa.Column('ultimo_numero_lido', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['conta_id'], ['conta.id'], name=op.f('fk_leitura_chat_conta_id_conta')),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_leitura_chat_edital_id_edital')),
    sa.PrimaryKeyConstraint('edital_id', 'conta_id', name=op.f('pk_leitura_chat'))
    )

    op.create_table('mensagem',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('criado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('edital_id', sa.Integer(), nullable=False),
    sa.Column('conversa_id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.Integer(), nullable=False),
    sa.Column('autor_id', sa.Integer(), nullable=False),
    sa.Column('lado', sa.String(length=16), nullable=False),
    sa.Column('conteudo_md', sa.Text(), nullable=False),
    sa.Column('origem', sa.String(length=16), nullable=False),
    sa.Column('chave_idempotencia', sa.String(length=100), nullable=False),
    sa.Column('em_resposta_a', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['autor_id'], ['conta.id'], name=op.f('fk_mensagem_autor_id_conta')),
    sa.ForeignKeyConstraint(['conversa_id'], ['conversa.id'], name=op.f('fk_mensagem_conversa_id_conversa')),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_mensagem_edital_id_edital')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_mensagem')),
    sa.UniqueConstraint('edital_id', 'autor_id', 'chave_idempotencia', name='uq_mensagem_chave'),
    sa.UniqueConstraint('edital_id', 'numero', name='uq_mensagem_edital_numero')
    )
    op.create_index(op.f('ix_mensagem_conversa_id'), 'mensagem', ['conversa_id'], unique=False)

    op.create_table('material',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('criado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('edital_id', sa.Integer(), nullable=False),
    sa.Column('professor_id', sa.Integer(), nullable=False),
    sa.Column('mensagem_id', sa.Integer(), nullable=True),
    sa.Column('nome', sa.String(length=255), nullable=False),
    sa.Column('descricao_md', sa.Text(), nullable=False),
    sa.Column('nome_arquivo', sa.String(length=255), nullable=False),
    sa.Column('tamanho', sa.Integer(), nullable=True),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('caminho', sa.String(length=255), nullable=True),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('token_envio_hash', sa.String(length=64), nullable=True),
    sa.Column('envio_expira_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('atualizado_em', app.db.models.UTCDateTime(), nullable=False),
    sa.Column('removido_em', app.db.models.UTCDateTime(), nullable=True),
    sa.Column('removido_por', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['edital_id'], ['edital.id'], name=op.f('fk_material_edital_id_edital')),
    sa.ForeignKeyConstraint(['mensagem_id'], ['mensagem.id'], name=op.f('fk_material_mensagem_id_mensagem')),
    sa.ForeignKeyConstraint(['professor_id'], ['conta.id'], name=op.f('fk_material_professor_id_conta')),
    sa.ForeignKeyConstraint(['removido_por'], ['conta.id'], name=op.f('fk_material_removido_por_conta')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_material')),
    sa.UniqueConstraint('token_envio_hash', name=op.f('uq_material_token_envio_hash'))
    )
    op.create_index(op.f('ix_material_edital_id'), 'material', ['edital_id'], unique=False)
    op.create_index(op.f('ix_material_mensagem_id'), 'material', ['mensagem_id'], unique=False)
    op.create_index(op.f('ix_material_sha256'), 'material', ['sha256'], unique=False)


def downgrade() -> None:
    # Remove só as tabelas desta migração (e, com elas, seus índices).
    op.drop_table('material')
    op.drop_table('mensagem')
    op.drop_table('leitura_chat')
    op.drop_table('conversa')
