"""catch-up read marks

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-14 23:37:48.391673
"""
import sqlalchemy as sa
from alembic import op

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:

    op.create_table('catchup_marks',
    sa.Column('campaign_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_catchup_marks_campaign_id_campaigns'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_catchup_marks_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_catchup_marks')),
    sa.UniqueConstraint('campaign_id', 'user_id', name='uq_catchup_marks_campaign_user')
    )



def downgrade() -> None:

    op.drop_table('catchup_marks')

