"""wiki pages, links and revisions

Revision ID: 0011
Revises: 0008
Create Date: 2026-12-14 23:26:14.679306
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0011'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:

    op.create_table('wiki_pages',
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('parent_id', sa.Uuid(), nullable=True),
    sa.Column('author_id', sa.Uuid(), nullable=True),
    sa.Column('updated_by_id', sa.Uuid(), nullable=True),
    sa.Column('page_type', sa.String(length=20), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('attributes', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('summary', sa.String(length=500), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('dm_notes', sa.Text(), nullable=False),
    sa.Column('visibility', sa.String(length=10), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('player_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_wiki_pages_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_wiki_pages_campaign_id_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['parent_id'], ['wiki_pages.id'], name=op.f('fk_wiki_pages_parent_id_wiki_pages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_wiki_pages_updated_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_wiki_pages'))
    )
    op.create_index(op.f('ix_wiki_pages_campaign_id'), 'wiki_pages', ['campaign_id'], unique=False)
    op.create_index(op.f('ix_wiki_pages_parent_id'), 'wiki_pages', ['parent_id'], unique=False)
    op.create_index(op.f('ix_wiki_pages_player_updated_at'), 'wiki_pages', ['player_updated_at'], unique=False)
    op.create_index(op.f('ix_wiki_pages_visibility'), 'wiki_pages', ['visibility'], unique=False)
    op.create_index('uq_wiki_pages_campaign_title', 'wiki_pages', ['campaign_id', sa.literal_column('lower(title)')], unique=True)
    op.create_table('wiki_links',
    sa.Column('page_id', sa.Uuid(), nullable=False),
    sa.Column('target_type', sa.String(length=20), nullable=False),
    sa.Column('target_id', sa.Uuid(), nullable=False),
    sa.Column('dm_only', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['page_id'], ['wiki_pages.id'], name=op.f('fk_wiki_links_page_id_wiki_pages'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_wiki_links')),
    sa.UniqueConstraint('page_id', 'target_type', 'target_id', name='uq_wiki_links_target')
    )
    op.create_index(op.f('ix_wiki_links_page_id'), 'wiki_links', ['page_id'], unique=False)
    op.create_index('ix_wiki_links_target', 'wiki_links', ['target_type', 'target_id'], unique=False)
    op.create_table('wiki_revisions',
    sa.Column('page_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('author_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('note', sa.String(length=200), nullable=False),
    sa.Column('snapshot', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_wiki_revisions_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['page_id'], ['wiki_pages.id'], name=op.f('fk_wiki_revisions_page_id_wiki_pages'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_wiki_revisions')),
    sa.UniqueConstraint('page_id', 'number', name='uq_wiki_revisions_page_number')
    )
    op.create_index(op.f('ix_wiki_revisions_page_id'), 'wiki_revisions', ['page_id'], unique=False)



def downgrade() -> None:

    op.drop_index(op.f('ix_wiki_revisions_page_id'), table_name='wiki_revisions')
    op.drop_table('wiki_revisions')
    op.drop_index('ix_wiki_links_target', table_name='wiki_links')
    op.drop_index(op.f('ix_wiki_links_page_id'), table_name='wiki_links')
    op.drop_table('wiki_links')
    op.drop_index('uq_wiki_pages_campaign_title', table_name='wiki_pages')
    op.drop_index(op.f('ix_wiki_pages_visibility'), table_name='wiki_pages')
    op.drop_index(op.f('ix_wiki_pages_player_updated_at'), table_name='wiki_pages')
    op.drop_index(op.f('ix_wiki_pages_parent_id'), table_name='wiki_pages')
    op.drop_index(op.f('ix_wiki_pages_campaign_id'), table_name='wiki_pages')
    op.drop_table('wiki_pages')

