"""downtime activities, crafting recipes and requests

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-20 20:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def _stamps():
    return [sa.Column('id', sa.Uuid(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade() -> None:
    op.create_table('downtime_activities',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('costs', JSON, nullable=False),
        sa.Column('inputs', JSON, nullable=False),
        sa.Column('outputs', JSON, nullable=False),
        sa.Column('rewards', JSON, nullable=False),
        sa.Column('needs_approval', sa.Boolean(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_downtime_activities_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_downtime_activities')),
    )
    op.create_index(op.f('ix_downtime_activities_campaign_id'), 'downtime_activities', ['campaign_id'])
    op.create_table('downtime_requests',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('activity_id', sa.Uuid(), nullable=True),
        sa.Column('activity_name', sa.String(length=120), nullable=False),
        sa.Column('character_id', sa.Uuid(), nullable=False),
        sa.Column('requested_by_id', sa.Uuid(), nullable=True),
        sa.Column('times', sa.Integer(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('result', sa.Text(), nullable=False),
        sa.Column('decided_by_id', sa.Uuid(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('txn_id', sa.Uuid(), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_downtime_requests_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['activity_id'], ['downtime_activities.id'], name=op.f('fk_downtime_requests_activity_id_downtime_activities'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_downtime_requests_character_id_characters'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_downtime_requests_requested_by_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], name=op.f('fk_downtime_requests_decided_by_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['txn_id'], ['economy_txns.id'], name=op.f('fk_downtime_requests_txn_id_economy_txns'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_downtime_requests')),
    )
    op.create_index(op.f('ix_downtime_requests_campaign_id'), 'downtime_requests', ['campaign_id'])
    op.create_index(op.f('ix_downtime_requests_character_id'), 'downtime_requests', ['character_id'])


def downgrade() -> None:
    op.drop_table('downtime_requests')
    op.drop_table('downtime_activities')
