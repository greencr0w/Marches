"""hub tradesmen, their downtime activities and cooldowns, and where each character is staying

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-20 23:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('tradesmen',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('hub_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('trade', sa.String(length=60), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('wiki_page_id', sa.Uuid(), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_tradesmen_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['hub_id'], ['hubs.id'], name=op.f('fk_tradesmen_hub_id_hubs'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['wiki_page_id'], ['wiki_pages.id'], name=op.f('fk_tradesmen_wiki_page_id_wiki_pages'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_tradesmen')),
    )
    op.create_index(op.f('ix_tradesmen_campaign_id'), 'tradesmen', ['campaign_id'])
    op.create_index(op.f('ix_tradesmen_hub_id'), 'tradesmen', ['hub_id'])
    op.add_column('downtime_activities', sa.Column('tradesman_id', sa.Uuid(), nullable=True))
    op.add_column('downtime_activities', sa.Column('cooldown_days', sa.Integer(), server_default='0', nullable=False))
    op.create_foreign_key(op.f('fk_downtime_activities_tradesman_id_tradesmen'), 'downtime_activities', 'tradesmen',
                          ['tradesman_id'], ['id'], ondelete='CASCADE')
    op.create_index(op.f('ix_downtime_activities_tradesman_id'), 'downtime_activities', ['tradesman_id'])
    op.add_column('characters', sa.Column('location_hub_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_characters_location_hub_id_hubs'), 'characters', 'hubs', ['location_hub_id'], ['id'],
                          ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_characters_location_hub_id_hubs'), 'characters', type_='foreignkey')
    op.drop_column('characters', 'location_hub_id')
    op.drop_index(op.f('ix_downtime_activities_tradesman_id'), 'downtime_activities')
    op.drop_constraint(op.f('fk_downtime_activities_tradesman_id_tradesmen'), 'downtime_activities', type_='foreignkey')
    op.drop_column('downtime_activities', 'cooldown_days')
    op.drop_column('downtime_activities', 'tradesman_id')
    op.drop_table('tradesmen')
