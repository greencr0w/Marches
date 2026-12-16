"""typed adventure fields

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-15 23:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'adventure_attribute_defs',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('key', sa.String(length=40), nullable=False),
        sa.Column('label', sa.String(length=80), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('options', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                  nullable=False),
        sa.Column('min_value', sa.Integer(), nullable=True),
        sa.Column('max_value', sa.Integer(), nullable=True),
        sa.Column('required', sa.Boolean(), nullable=False),
        sa.Column('dm_only', sa.Boolean(), nullable=False),
        sa.Column('filterable', sa.Boolean(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'],
                                name=op.f('fk_adventure_attribute_defs_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_adventure_attribute_defs')),
        sa.UniqueConstraint('campaign_id', 'key', name='uq_adventure_attribute_defs_campaign_key'),
    )
    op.create_index(op.f('ix_adventure_attribute_defs_campaign_id'), 'adventure_attribute_defs', ['campaign_id'],
                    unique=False)
    op.add_column('adventures', sa.Column(
        'attributes', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
        server_default='{}', nullable=False))


def downgrade() -> None:
    op.drop_column('adventures', 'attributes')
    op.drop_index(op.f('ix_adventure_attribute_defs_campaign_id'), table_name='adventure_attribute_defs')
    op.drop_table('adventure_attribute_defs')
