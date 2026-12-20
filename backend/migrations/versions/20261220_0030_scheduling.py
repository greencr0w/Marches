"""scheduling: calendar feeds, repeating adventures, time polls

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-20 18:30:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def _stamps():
    return [
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table('calendar_feeds',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token', sa.String(length=64), nullable=False),
        sa.Column('last_read_at', sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_calendar_feeds_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_calendar_feeds')),
        sa.UniqueConstraint('user_id', name=op.f('uq_calendar_feeds_user_id')),
        sa.UniqueConstraint('token', name=op.f('uq_calendar_feeds_token')),
    )
    op.create_table('adventure_series',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('dm_id', sa.Uuid(), nullable=True),
        sa.Column('anchor_local', sa.String(length=16), nullable=False),
        sa.Column('every_weeks', sa.Integer(), nullable=False),
        sa.Column('post_days_before', sa.Integer(), nullable=False),
        sa.Column('until', sa.Date(), nullable=True),
        sa.Column('max_occurrences', sa.Integer(), nullable=True),
        sa.Column('next_index', sa.Integer(), nullable=False),
        sa.Column('created_count', sa.Integer(), nullable=False),
        sa.Column('skip_dates', JSON, nullable=False),
        sa.Column('paused', sa.Boolean(), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_adventure_series_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['dm_id'], ['users.id'], name=op.f('fk_adventure_series_dm_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_adventure_series')),
    )
    op.create_index(op.f('ix_adventure_series_campaign_id'), 'adventure_series', ['campaign_id'])
    op.add_column('adventures', sa.Column('series_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_adventures_series_id_adventure_series'), 'adventures', 'adventure_series',
                          ['series_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_adventures_series_id'), 'adventures', ['series_id'])
    op.create_table('time_polls',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('adventure_id', sa.Uuid(), nullable=False),
        sa.Column('created_by_id', sa.Uuid(), nullable=True),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('options', JSON, nullable=False),
        sa.Column('closes_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('chosen', sa.Integer(), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_time_polls_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['adventure_id'], ['adventures.id'], name=op.f('fk_time_polls_adventure_id_adventures'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_time_polls_created_by_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_time_polls')),
    )
    op.create_index(op.f('ix_time_polls_campaign_id'), 'time_polls', ['campaign_id'])
    op.create_index(op.f('ix_time_polls_adventure_id'), 'time_polls', ['adventure_id'])
    op.create_table('time_poll_votes',
        sa.Column('poll_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('choices', JSON, nullable=False),
        sa.Column('note', sa.String(length=200), nullable=False),
        *_stamps(),
        sa.ForeignKeyConstraint(['poll_id'], ['time_polls.id'], name=op.f('fk_time_poll_votes_poll_id_time_polls'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_time_poll_votes_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_time_poll_votes')),
        sa.UniqueConstraint('poll_id', 'user_id', name='uq_time_poll_votes_poll_user'),
    )
    op.create_index(op.f('ix_time_poll_votes_poll_id'), 'time_poll_votes', ['poll_id'])


def downgrade() -> None:
    op.drop_table('time_poll_votes')
    op.drop_table('time_polls')
    op.drop_index(op.f('ix_adventures_series_id'), table_name='adventures')
    op.drop_constraint(op.f('fk_adventures_series_id_adventure_series'), 'adventures', type_='foreignkey')
    op.drop_column('adventures', 'series_id')
    op.drop_table('adventure_series')
    op.drop_table('calendar_feeds')
