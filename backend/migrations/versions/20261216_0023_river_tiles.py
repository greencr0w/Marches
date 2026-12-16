"""seed built-in river tiles

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-16 00:10:00
"""
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

# Painted art for these lives in frontend/src/art/tiles/<key>.webp. (key, name, colour)
TILES = [
    ("river-plains", "River (grassland)", "#8fb38a"),
    ("river-forest", "River (forest)", "#4f7f5a"),
    ("river-hills", "River (hills)", "#8f9a7a"),
    ("river-mountains", "River (mountains)", "#7d8288"),
    ("river-swamp", "River (swamp)", "#61785f"),
    ("river-desert", "River (desert)", "#c9b98a"),
    ("river-end-plains", "River source (grassland)", "#8fb38a"),
    ("river-end-forest", "River source (forest)", "#4f7f5a"),
    ("river-end-swamp", "River source (swamp)", "#61785f"),
    ("river-end-desert", "River source (desert)", "#c9b98a"),
]


def upgrade() -> None:
    table = sa.table(
        "tile_definitions",
        sa.column("id", sa.Uuid),
        sa.column("campaign_id", sa.Uuid),
        sa.column("key", sa.String),
        sa.column("name", sa.String),
        sa.column("category", sa.String),
        sa.column("color", sa.String),
        sa.column("glyph", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        table,
        [
            {"id": uuid.uuid5(uuid.NAMESPACE_URL, f"marches:tile:{k}"), "campaign_id": None, "key": k, "name": n,
             "category": "River", "color": col, "glyph": "~", "created_at": now, "updated_at": now}
            for k, n, col in TILES
        ],
    )


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in TILES)
    op.execute(f"DELETE FROM tile_definitions WHERE campaign_id IS NULL AND key IN ({keys})")
