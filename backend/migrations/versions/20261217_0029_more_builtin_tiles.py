"""seed more built-in tiles: biomes, landforms, roads and edge-matched rivers

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-17 23:30:00
"""
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None

# (key, name, category, colour). Art: frontend/src/art/terrain.ts (woodcut, plus drawn
# rivers, roads, coasts and chasms that meet the matching edge of the next hex). A painted
# frontend/src/art/tiles/<key>.webp replaces the woodcut when there is one.
TILES = [
    # Biomes
    ("rainforest", "Tropical rainforest", "Jungle", "#3f7a45"),
    ("jungle-dense", "Dense jungle", "Jungle", "#336a3a"),
    ("jungle-ancient", "Ancient jungle", "Jungle", "#2a5a32"),
    ("bamboo", "Bamboo forest", "Jungle", "#7aa05a"),
    ("jungle-overgrown", "Overgrown jungle", "Jungle", "#45724a"),
    ("forest-fey", "Feywild forest", "Magical", "#5a8f78"),
    ("forest-mushroom", "Glowing mushroom forest", "Magical", "#76699a"),
    ("forest-crystal", "Crystal forest", "Magical", "#8fb0bd"),
    ("forest-corrupted", "Corrupted forest", "Magical", "#5a5246"),
    ("flower-meadow", "Magical flower meadow", "Magical", "#c4c98e"),
    ("desert-redrock", "Red-rock desert", "Desert", "#c98a62"),
    ("badlands", "Badlands", "Desert", "#b4906e"),
    ("mesas", "Desert mesas", "Desert", "#cc9f6c"),
    ("salt-flats", "Salt flats", "Desert", "#e8e3d4"),
    ("coast-cliffs", "Coastal cliffs", "Coast", "#9aa08a"),
    ("beach", "Sandy beaches", "Coast", "#e3d29a"),
    ("coast-rocky", "Rocky coastline", "Coast", "#a4a596"),
    ("coral-reef", "Coral reef", "Coast", "#6fb0b8"),
    ("caverns", "Natural caverns", "Underground", "#7a6e60"),
    ("caverns-crystal", "Crystal caverns", "Underground", "#7a8698"),
    ("forest-fungal", "Fungal forest", "Underground", "#77735c"),
    ("underdark", "Underdark", "Underground", "#5a5060"),
    ("wasteland-cursed", "Cursed wasteland", "Wasteland", "#7a6a62"),
    ("ash-fields", "Ash fields", "Wasteland", "#8a8480"),
    ("moor-haunted", "Haunted moorland", "Wasteland", "#848a72"),
    # Landforms
    ("canyon", "Deep canyon", "Hills", "#b8865f"),
    ("ravine", "Narrow ravine", "Hills", "#a8a26a"),
    ("gorge", "Rocky gorge", "Hills", "#9a8f74"),
    ("plateau", "Mountain plateau", "Mountains", "#a2967c"),
    ("mountain-pass", "Mountain pass", "Mountains", "#8a7e72"),
    ("mountain-crater", "Mountain crater", "Mountains", "#857a70"),
    ("glacier", "Glacier", "Tundra", "#d5e3ea"),
    ("ice-field", "Ice field", "Tundra", "#e6eef2"),
    ("cliff-edge", "Rocky cliff edge", "Hills", "#a0957e"),
    ("coast-sea-caves", "Coastal cliffs and sea caves", "Coast", "#9aa08a"),
    ("rapids", "Rapids", "River", "#a9c08a"),
    ("river-fork", "River fork", "River", "#a9c08a"),
    ("river-delta", "River delta", "River", "#9aaa80"),
    ("river-mouth", "River mouth", "River", "#a9c08a"),
    ("underground-lake", "Underground lake", "Underground", "#7a6e60"),
    ("crater-lake", "Volcanic crater lake", "Mountains", "#7a5a50"),
    # Roads, bridges and travel
    ("road-straight", "Straight dirt road", "Road", "#b5c98a"),
    ("road-curve", "Curved dirt road", "Road", "#b5c98a"),
    ("road-stone", "Stone road", "Road", "#b5c98a"),
    ("road-crossroads", "Road crossroads", "Road", "#b5c98a"),
    ("road-junction", "Three-way road junction", "Road", "#b5c98a"),
    ("bridge-stone", "Stone bridge", "Road", "#b5c98a"),
    ("bridge-wood", "Wooden bridge", "Road", "#b5c98a"),
    ("river-ford", "River ford", "Road", "#b5c98a"),
    ("forest-trail", "Forest trail", "Road", "#5f8f4e"),
    ("mountain-road", "Mountain road", "Road", "#8a7e72"),
    # Rivers that connect to the next hex
    ("river-straight", "Straight river", "River", "#b5c98a"),
    ("river-bend-gentle", "Gentle river bend", "River", "#b5c98a"),
    ("river-bend-sharp", "Sharp river bend", "River", "#b5c98a"),
    ("river-junction-3", "Three-way river junction", "River", "#b5c98a"),
    ("river-junction-4", "Four-way river junction", "River", "#b5c98a"),
    ("river-source", "River source", "River", "#b5c98a"),
    ("river-waterfall", "River waterfall", "River", "#a8a26a"),
    ("river-crossing", "River crossing", "River", "#b5c98a"),
    ("river-estuary", "River estuary", "River", "#b5c98a"),
    ("river-ending", "River ending", "River", "#b5c98a"),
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
             "category": c, "color": col, "glyph": "", "created_at": now, "updated_at": now}
            for k, n, c, col in TILES
        ],
    )


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _, _ in TILES)
    op.execute(f"DELETE FROM tile_definitions WHERE campaign_id IS NULL AND key IN ({keys})")
