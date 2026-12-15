"""character sheet imports

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14 22:33:24.644433
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('character_sheet_imports',
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('character_id', sa.Uuid(), nullable=True),
    sa.Column('user_id', sa.Uuid(), nullable=True),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('method', sa.String(length=10), nullable=False),
    sa.Column('external_id', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('snapshot', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('report', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('error', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_character_sheet_imports_campaign_id_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_character_sheet_imports_character_id_characters'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_character_sheet_imports_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_character_sheet_imports'))
    )
    op.create_index(op.f('ix_character_sheet_imports_campaign_id'), 'character_sheet_imports', ['campaign_id'], unique=False)
    op.create_index(op.f('ix_character_sheet_imports_character_id'), 'character_sheet_imports', ['character_id'], unique=False)
    op.create_index(op.f('ix_character_sheet_imports_user_id'), 'character_sheet_imports', ['user_id'], unique=False)
    op.add_column('characters', sa.Column('sheet_provider', sa.String(length=30), server_default='', nullable=False))
    op.add_column('characters', sa.Column('sheet_external_id', sa.String(length=40), nullable=True))
    op.add_column('characters', sa.Column('sheet_synced_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_characters_sheet_source', 'characters', ['campaign_id', 'sheet_provider', 'sheet_external_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_characters_sheet_source', table_name='characters')
    op.drop_column('characters', 'sheet_synced_at')
    op.drop_column('characters', 'sheet_external_id')
    op.drop_column('characters', 'sheet_provider')
    op.drop_index(op.f('ix_character_sheet_imports_user_id'), table_name='character_sheet_imports')
    op.drop_index(op.f('ix_character_sheet_imports_character_id'), table_name='character_sheet_imports')
    op.drop_index(op.f('ix_character_sheet_imports_campaign_id'), table_name='character_sheet_imports')
    op.drop_table('character_sheet_imports')
