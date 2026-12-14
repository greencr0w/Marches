"""hidden maps and DM-only tiles

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-14 22:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('maps', sa.Column('visible_to_players', sa.Boolean(), server_default='true', nullable=False))
    op.add_column('tile_definitions', sa.Column('dm_only', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    op.drop_column('tile_definitions', 'dm_only')
    op.drop_column('maps', 'visible_to_players')
