"""wiki timeline pages: dated events on a page

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-15 23:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('wiki_pages', sa.Column(
        'events', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
        server_default='[]', nullable=False,
    ))


def downgrade() -> None:
    op.drop_column('wiki_pages', 'events')
