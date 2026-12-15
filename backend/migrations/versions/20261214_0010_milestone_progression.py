"""milestone progression

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-14 23:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('campaigns', sa.Column('progression', sa.String(length=10), server_default='xp', nullable=False))
    # Every campaign gets the "Milestone levels" currency, like XP and gold.
    op.execute("""
        INSERT INTO currencies (id, campaign_id, key, name, system, transferable, reset_period, reset_to,
                                position, created_at, updated_at)
        SELECT gen_random_uuid(), c.id, 'lvl', 'Milestone levels', true, false, 'none', 0, 2, now(), now()
        FROM campaigns c
        WHERE NOT EXISTS (SELECT 1 FROM currencies x WHERE x.campaign_id = c.id AND x.key = 'lvl')
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM currencies WHERE key = 'lvl' AND system
        AND NOT EXISTS (SELECT 1 FROM ledger_entries e WHERE e.currency_id = currencies.id)
    """)
    op.drop_column('campaigns', 'progression')
