"""world calendar and in-world dates on adventures

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-20 19:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('campaigns', sa.Column('world_calendar', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                         server_default='{}', nullable=False))
    op.add_column('adventures', sa.Column('world_day', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('adventures', 'world_day')
    op.drop_column('campaigns', 'world_calendar')
