"""factions, reputation, reputation requirements on adventures, faction prices in shops

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-20 20:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def _stamps():
    return [sa.Column('id', sa.Uuid(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table('factions',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('wiki_page_id', sa.Uuid(), nullable=True),
        sa.Column('visible', sa.Boolean(), nullable=False),
        sa.Column('ranks', JSON, nullable=False),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_factions_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['wiki_page_id'], ['wiki_pages.id'], name=op.f('fk_factions_wiki_page_id_wiki_pages'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_factions')),
    )
    op.create_index(op.f('ix_factions_campaign_id'), 'factions', ['campaign_id'])
    op.create_table('reputation_entries',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('faction_id', sa.Uuid(), nullable=False),
        sa.Column('character_id', sa.Uuid(), nullable=False),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=500), nullable=False),
        sa.Column('adventure_id', sa.Uuid(), nullable=True),
        sa.Column('author_id', sa.Uuid(), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_reputation_entries_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['faction_id'], ['factions.id'], name=op.f('fk_reputation_entries_faction_id_factions'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_reputation_entries_character_id_characters'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['adventure_id'], ['adventures.id'], name=op.f('fk_reputation_entries_adventure_id_adventures'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_reputation_entries_author_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_reputation_entries')),
    )
    op.create_index(op.f('ix_reputation_entries_campaign_id'), 'reputation_entries', ['campaign_id'])
    op.create_index(op.f('ix_reputation_entries_faction_id'), 'reputation_entries', ['faction_id'])
    op.create_index(op.f('ix_reputation_entries_character_id'), 'reputation_entries', ['character_id'])
    op.add_column('adventures', sa.Column('rep_requirements', JSON, server_default='[]', nullable=False))
    op.add_column('shops', sa.Column('faction_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_shops_faction_id_factions'), 'shops', 'factions', ['faction_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_shops_faction_id_factions'), 'shops', type_='foreignkey')
    op.drop_column('shops', 'faction_id')
    op.drop_column('adventures', 'rep_requirements')
    op.drop_table('reputation_entries')
    op.drop_table('factions')
