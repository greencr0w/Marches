"""hidden character sections

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-14 23:26:04.225343
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('characters', sa.Column('hidden_sections', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('characters', 'hidden_sections')
