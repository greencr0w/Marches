"""picture maps, marker links and party markers

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-14 23:40:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('map_markers', sa.Column('x', sa.Double(), nullable=True))
    op.add_column('map_markers', sa.Column('y', sa.Double(), nullable=True))
    op.add_column('map_markers', sa.Column('link_map_id', sa.Uuid(), nullable=True))
    op.add_column('map_markers', sa.Column('link_entry_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_map_markers_link_entry_id_journal_entries'), 'map_markers', 'journal_entries', ['link_entry_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key(op.f('fk_map_markers_link_map_id_maps'), 'map_markers', 'maps', ['link_map_id'], ['id'], ondelete='SET NULL')
    op.add_column('maps', sa.Column('image_id', sa.Uuid(), nullable=True))
    op.add_column('maps', sa.Column('image_width', sa.Integer(), nullable=True))
    op.add_column('maps', sa.Column('image_height', sa.Integer(), nullable=True))
    op.add_column('maps', sa.Column('parent_map_id', sa.Uuid(), nullable=True))
    op.add_column('maps', sa.Column('parent_q', sa.Integer(), nullable=True))
    op.add_column('maps', sa.Column('parent_r', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_maps_parent_map_id'), 'maps', ['parent_map_id'], unique=False)
    op.create_foreign_key(op.f('fk_maps_parent_map_id_maps'), 'maps', 'maps', ['parent_map_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key(op.f('fk_maps_image_id_media_files'), 'maps', 'media_files', ['image_id'], ['id'], ondelete='SET NULL')
    op.create_check_constraint(op.f('ck_maps_kind'), 'maps', "kind in ('hex','image')")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_maps_kind'), 'maps', type_='check')
    op.drop_constraint(op.f('fk_maps_image_id_media_files'), 'maps', type_='foreignkey')
    op.drop_constraint(op.f('fk_maps_parent_map_id_maps'), 'maps', type_='foreignkey')
    op.drop_index(op.f('ix_maps_parent_map_id'), table_name='maps')
    op.drop_column('maps', 'parent_r')
    op.drop_column('maps', 'parent_q')
    op.drop_column('maps', 'parent_map_id')
    op.drop_column('maps', 'image_height')
    op.drop_column('maps', 'image_width')
    op.drop_column('maps', 'image_id')
    op.drop_constraint(op.f('fk_map_markers_link_map_id_maps'), 'map_markers', type_='foreignkey')
    op.drop_constraint(op.f('fk_map_markers_link_entry_id_journal_entries'), 'map_markers', type_='foreignkey')
    op.drop_column('map_markers', 'link_entry_id')
    op.drop_column('map_markers', 'link_map_id')
    op.drop_column('map_markers', 'y')
    op.drop_column('map_markers', 'x')
