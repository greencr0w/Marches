"""table safety: lines and veils, members' limits, content notes, concerns

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-20 19:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.add_column('campaigns', sa.Column('safety', JSON, server_default='{}', nullable=False))
    op.add_column('campaign_members', sa.Column('safety', JSON, server_default='{}', nullable=False))
    op.add_column('adventures', sa.Column('content_notes', JSON, server_default='[]', nullable=False))
    op.create_table('safety_reports',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('adventure_id', sa.Uuid(), nullable=True),
        sa.Column('author_id', sa.Uuid(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('resolved_by_id', sa.Uuid(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('response', sa.Text(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_safety_reports_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['adventure_id'], ['adventures.id'], name=op.f('fk_safety_reports_adventure_id_adventures'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_safety_reports_author_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['resolved_by_id'], ['users.id'], name=op.f('fk_safety_reports_resolved_by_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_safety_reports')),
    )
    op.create_index(op.f('ix_safety_reports_campaign_id'), 'safety_reports', ['campaign_id'])


def downgrade() -> None:
    op.drop_table('safety_reports')
    op.drop_column('adventures', 'content_notes')
    op.drop_column('campaign_members', 'safety')
    op.drop_column('campaigns', 'safety')
