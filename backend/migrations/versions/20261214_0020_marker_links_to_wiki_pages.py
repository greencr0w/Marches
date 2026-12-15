"""marker links to wiki pages

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-15 15:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('map_markers', sa.Column('link_page_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_map_markers_link_page_id'), 'map_markers', ['link_page_id'], unique=False)
    op.create_foreign_key(op.f('fk_map_markers_link_page_id_wiki_pages'), 'map_markers', 'wiki_pages', ['link_page_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_map_markers_link_page_id_wiki_pages'), 'map_markers', type_='foreignkey')
    op.drop_index(op.f('ix_map_markers_link_page_id'), table_name='map_markers')
    op.drop_column('map_markers', 'link_page_id')
