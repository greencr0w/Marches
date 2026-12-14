"""player cartography: routes and suspected sites drawn by players

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14 23:50:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'map_sketches',
        sa.Column('map_id', sa.Uuid(), nullable=False),
        sa.Column('author_id', sa.Uuid(), nullable=True),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('label', sa.String(length=120), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('points', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('review_note', sa.Text(), nullable=False),
        sa.Column('reviewed_by_id', sa.Uuid(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind in ('route','site')", name=op.f('ck_map_sketches_kind')),
        sa.CheckConstraint("status in ('draft','submitted','accepted','rejected')", name=op.f('ck_map_sketches_status')),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_map_sketches_author_id_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['map_id'], ['maps.id'], name=op.f('fk_map_sketches_map_id_maps'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['reviewed_by_id'], ['users.id'], name=op.f('fk_map_sketches_reviewed_by_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_map_sketches')),
    )
    op.create_index(op.f('ix_map_sketches_author_id'), 'map_sketches', ['author_id'], unique=False)
    op.create_index(op.f('ix_map_sketches_map_id'), 'map_sketches', ['map_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_map_sketches_map_id'), table_name='map_sketches')
    op.drop_index(op.f('ix_map_sketches_author_id'), table_name='map_sketches')
    op.drop_table('map_sketches')
