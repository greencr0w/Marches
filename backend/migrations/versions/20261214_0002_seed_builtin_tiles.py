"""seed built-in terrain tiles

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14
"""
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Plain colour + glyph tiles so the map works before anyone uploads artwork.
# (key, name, category, colour, glyph)
TILES = [
    ("plains", "Grassland", "Plains", "#b5c98a", ""),
    ("farmland", "Farmland", "Plains", "#d6c77a", "≡"),
    ("scrub", "Scrubland", "Plains", "#c2b98a", "⁖"),
    ("forest", "Forest", "Forest", "#5f8f4e", "♣"),
    ("forest-dense", "Dense forest", "Forest", "#3f6b3a", "♣♣"),
    ("forest-ancient", "Ancient forest", "Forest", "#2f5233", "♠"),
    ("hills", "Hills", "Hills", "#a8a26a", "⌒"),
    ("hills-rocky", "Rocky hills", "Hills", "#9a8f74", "⌒"),
    ("mountains", "Mountains", "Mountains", "#8a7e72", "▲"),
    ("mountains-snow", "Snowy peaks", "Mountains", "#c9cdd3", "▲"),
    ("volcano", "Volcanic", "Mountains", "#6b4a42", "▲"),
    ("swamp", "Swamp", "Swamp", "#6f7f5a", "≈"),
    ("marsh", "Marsh", "Swamp", "#87977a", "‴"),
    ("lake", "Lake", "Water", "#6fa3c7", ""),
    ("ocean", "Ocean", "Water", "#3f6f99", "∿"),
    ("coast", "Coast", "Water", "#9cc3d5", ""),
    ("desert", "Desert", "Desert", "#e3cc8f", ""),
    ("dunes", "Dunes", "Desert", "#d9b871", "∽"),
    ("tundra", "Tundra", "Tundra", "#d8dfdc", ""),
    ("snowfield", "Snowfield", "Tundra", "#f1f4f5", "*"),
    ("village", "Village", "Special", "#d9a066", "⌂"),
    ("town", "Town", "Special", "#c4834a", "⌂⌂"),
    ("ruins", "Ruins", "Special", "#9b8b7a", "⛫"),
    ("dungeon", "Dungeon entrance", "Special", "#5a4a5e", "☗"),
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
             "category": c, "color": col, "glyph": g, "created_at": now, "updated_at": now}
            for k, n, c, col, g in TILES
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM tile_definitions WHERE campaign_id IS NULL")
