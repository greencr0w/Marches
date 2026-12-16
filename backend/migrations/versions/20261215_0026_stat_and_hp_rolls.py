"""stat and hp rolls

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-15 23:40:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('character_rolls',
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('character_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('level', sa.Integer(), nullable=False),
    sa.Column('formula', sa.String(length=40), nullable=False),
    sa.Column('detail', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('voided_by_id', sa.Uuid(), nullable=True),
    sa.Column('void_reason', sa.String(length=300), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_character_rolls_campaign_id_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_character_rolls_character_id_characters'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_character_rolls_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['voided_by_id'], ['users.id'], name=op.f('fk_character_rolls_voided_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_character_rolls'))
    )
    op.create_index(op.f('ix_character_rolls_campaign_id'), 'character_rolls', ['campaign_id'], unique=False)
    op.create_index(op.f('ix_character_rolls_character_id'), 'character_rolls', ['character_id'], unique=False)
    op.create_index('uq_character_rolls_live', 'character_rolls', ['character_id', 'kind', 'level'], unique=True, postgresql_where=sa.text('voided_at IS NULL'))
    op.add_column('campaigns', sa.Column('stat_roll_formula', sa.String(length=40), server_default='4d6kh3', nullable=False))
    op.add_column('campaigns', sa.Column('hp_rolls', sa.Boolean(), server_default='true', nullable=False))


def downgrade() -> None:
    op.drop_column('campaigns', 'hp_rolls')
    op.drop_column('campaigns', 'stat_roll_formula')
    op.drop_index('uq_character_rolls_live', table_name='character_rolls', postgresql_where=sa.text('voided_at IS NULL'))
    op.drop_index(op.f('ix_character_rolls_character_id'), table_name='character_rolls')
    op.drop_index(op.f('ix_character_rolls_campaign_id'), table_name='character_rolls')
    op.drop_table('character_rolls')
