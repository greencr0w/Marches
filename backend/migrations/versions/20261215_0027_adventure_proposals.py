"""adventure proposals

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-16 00:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('adventure_proposals',
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('author_id', sa.Uuid(), nullable=True),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('pitch', sa.Text(), nullable=False),
    sa.Column('destination', sa.String(length=160), nullable=False),
    sa.Column('hub_id', sa.Uuid(), nullable=True),
    sa.Column('level_min', sa.Integer(), nullable=False),
    sa.Column('level_max', sa.Integer(), nullable=False),
    sa.Column('when', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('decided_by_id', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decline_reason', sa.String(length=500), nullable=False),
    sa.Column('adventure_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['adventure_id'], ['adventures.id'], name=op.f('fk_adventure_proposals_adventure_id_adventures'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_adventure_proposals_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_adventure_proposals_campaign_id_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], name=op.f('fk_adventure_proposals_decided_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['hub_id'], ['hubs.id'], name=op.f('fk_adventure_proposals_hub_id_hubs'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_adventure_proposals'))
    )
    op.create_index(op.f('ix_adventure_proposals_adventure_id'), 'adventure_proposals', ['adventure_id'], unique=False)
    op.create_index(op.f('ix_adventure_proposals_author_id'), 'adventure_proposals', ['author_id'], unique=False)
    op.create_index(op.f('ix_adventure_proposals_campaign_id'), 'adventure_proposals', ['campaign_id'], unique=False)
    op.create_index(op.f('ix_adventure_proposals_status'), 'adventure_proposals', ['status'], unique=False)
    op.create_table('proposal_interest',
    sa.Column('proposal_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('character_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_proposal_interest_character_id_characters'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['proposal_id'], ['adventure_proposals.id'], name=op.f('fk_proposal_interest_proposal_id_adventure_proposals'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_proposal_interest_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_proposal_interest')),
    sa.UniqueConstraint('proposal_id', 'user_id', name='uq_proposal_interest_user')
    )
    op.create_index(op.f('ix_proposal_interest_proposal_id'), 'proposal_interest', ['proposal_id'], unique=False)
    op.add_column('campaigns', sa.Column('player_proposals', sa.Boolean(), server_default='true', nullable=False))


def downgrade() -> None:
    op.drop_column('campaigns', 'player_proposals')
    op.drop_index(op.f('ix_proposal_interest_proposal_id'), table_name='proposal_interest')
    op.drop_table('proposal_interest')
    op.drop_index(op.f('ix_adventure_proposals_status'), table_name='adventure_proposals')
    op.drop_index(op.f('ix_adventure_proposals_campaign_id'), table_name='adventure_proposals')
    op.drop_index(op.f('ix_adventure_proposals_author_id'), table_name='adventure_proposals')
    op.drop_index(op.f('ix_adventure_proposals_adventure_id'), table_name='adventure_proposals')
    op.drop_table('adventure_proposals')
