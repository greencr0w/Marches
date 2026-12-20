"""wiki pages and map markers known only to some characters

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-20 22:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('wiki_page_knowledge',
        sa.Column('page_id', sa.Uuid(), nullable=False),
        sa.Column('character_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['page_id'], ['wiki_pages.id'], name=op.f('fk_wiki_page_knowledge_page_id_wiki_pages'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_wiki_page_knowledge_character_id_characters'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('page_id', 'character_id', name=op.f('pk_wiki_page_knowledge')),
    )
    op.create_index(op.f('ix_wiki_page_knowledge_character_id'), 'wiki_page_knowledge', ['character_id'])
    op.create_table('marker_knowledge',
        sa.Column('marker_id', sa.Uuid(), nullable=False),
        sa.Column('character_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['marker_id'], ['map_markers.id'], name=op.f('fk_marker_knowledge_marker_id_map_markers'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_marker_knowledge_character_id_characters'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('marker_id', 'character_id', name=op.f('pk_marker_knowledge')),
    )
    op.create_index(op.f('ix_marker_knowledge_character_id'), 'marker_knowledge', ['character_id'])


def downgrade() -> None:
    # Pages and markers that were "known" fall back to DMs only.
    op.execute("UPDATE wiki_pages SET visibility = 'dm' WHERE visibility = 'known'")
    op.execute("UPDATE map_markers SET visibility = 'dm_only' WHERE visibility = 'known'")
    op.drop_table('marker_knowledge')
    op.drop_table('wiki_page_knowledge')
