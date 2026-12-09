"""controle de tempo (SPEC §6.14)

Acrescenta três colunas a tabelas existentes, com `ALTER TABLE ... ADD COLUMN`, que no SQLite só
reescreve o esquema guardado e não recria a tabela nem toca nas linhas:

- `edital.controle_tempo` (bool, padrão falso): a opção que mostra o tempo;
- `edital.tempo_alvo_s` (nulo = derivado das regras do simulado);
- `sessao_questao.rascunho_tempo_s` (nulo): tempo somado das visitas à questão no simulado.

Nenhuma coluna existente muda. `tentativa.tempo_gasto_s` já existia.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('edital', sa.Column('controle_tempo', sa.Boolean(), server_default=sa.text('0'), nullable=False))
    op.add_column('edital', sa.Column('tempo_alvo_s', sa.Integer(), nullable=True))
    op.add_column('sessao_questao', sa.Column('rascunho_tempo_s', sa.Integer(), nullable=True))


def downgrade() -> None:
    # `DROP COLUMN` nativo (SQLite 3.35+): remove só as colunas desta migração, sem recriar as tabelas.
    op.drop_column('sessao_questao', 'rascunho_tempo_s')
    op.drop_column('edital', 'tempo_alvo_s')
    op.drop_column('edital', 'controle_tempo')
