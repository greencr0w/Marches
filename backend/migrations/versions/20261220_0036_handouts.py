"""handouts for a session's party, chosen characters or everyone

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-20 21:30:00
"""
import sqlalchemy as sa
from alembic import op

revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('handouts',
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('adventure_id', sa.Uuid(), nullable=True),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('image_id', sa.Uuid(), nullable=True),
        sa.Column('audience', sa.String(length=12), nullable=False),
        sa.Column('released_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_id', sa.Uuid(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_handouts_campaign_id_campaigns'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['adventure_id'], ['adventures.id'], name=op.f('fk_handouts_adventure_id_adventures'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['image_id'], ['media_files.id'], name=op.f('fk_handouts_image_id_media_files'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_handouts_created_by_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_handouts')),
    )
    op.create_index(op.f('ix_handouts_campaign_id'), 'handouts', ['campaign_id'])
    op.create_index(op.f('ix_handouts_adventure_id'), 'handouts', ['adventure_id'])
    op.create_table('handout_recipients',
        sa.Column('handout_id', sa.Uuid(), nullable=False),
        sa.Column('character_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['handout_id'], ['handouts.id'], name=op.f('fk_handout_recipients_handout_id_handouts'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['character_id'], ['characters.id'], name=op.f('fk_handout_recipients_character_id_characters'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('handout_id', 'character_id', name=op.f('pk_handout_recipients')),
    )
    op.create_index(op.f('ix_handout_recipients_character_id'), 'handout_recipients', ['character_id'])


def downgrade() -> None:
    op.drop_table('handout_recipients')
    op.drop_table('handouts')
