"""random tables for encounters, weather and rumours, and the rolls made on them

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-20 21:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def _stamps():
    return [sa.Column('id', sa.Uuid(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table('random_tables',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('chance', sa.Integer(), nullable=False),
        sa.Column('entries', JSON, nullable=False),
        sa.Column('terrains', JSON, nullable=False),
        sa.Column('hub_id', sa.Uuid(), nullable=True),
        sa.Column('hub_radius', sa.Integer(), nullable=False),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_random_tables_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id'], name=op.f('fk_random_tables_hub_id_hubs'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_random_tables')),
    )
    op.create_index(op.f('ix_random_tables_campaign_id'), 'random_tables', ['campaign_id'])
    op.create_table('random_rolls',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('table_id', sa.Uuid(), nullable=True),
        sa.Column('table_name', sa.String(length=120), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('result', sa.Text(), nullable=False),
        sa.Column('map_id', sa.Uuid(), nullable=True),
        sa.Column('q', sa.Integer(), nullable=True),
        sa.Column('r', sa.Integer(), nullable=True),
        sa.Column('rolled_by_id', sa.Uuid(), nullable=True),
        sa.Column('lead_id', sa.Uuid(), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_random_rolls_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['table_id'], ['random_tables.id'], name=op.f('fk_random_rolls_table_id_random_tables'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['map_id'], ['maps.id'], name=op.f('fk_random_rolls_map_id_maps'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['rolled_by_id'], ['users.id'], name=op.f('fk_random_rolls_rolled_by_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], name=op.f('fk_random_rolls_lead_id_leads'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_random_rolls')),
    )
    op.create_index(op.f('ix_random_rolls_campaign_id'), 'random_rolls', ['campaign_id'])


def downgrade() -> None:
    op.drop_table('random_rolls')
    op.drop_table('random_tables')
