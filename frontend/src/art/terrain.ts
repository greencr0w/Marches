// Woodcut terrain art for the hex map. Built-in tiles (seeded in migration 0002) get art
// by key; custom tiles without an uploaded image fall back to their category's art, and
// tiles in an unknown category keep their glyph. Built-in tiles with a painted image in
// ./tiles (named by tile key) show that instead of the woodcut texture and icon.
import type { Marker, Tile } from "../lib/types";
import type { GameIcon } from "./gameIcons.generated";

/** Engraved texture laid over the hex fill. Patterns live in MapArtDefs. */
export type Hatch = "grass" | "dots" | "arcs" | "diagonal" | "marsh" | "waves" | "stipple" | "cross" | "snow";

export interface TerrainArt {
  icon: GameIcon;
  /** 2 = a pair of smaller icons, for dense or busy terrain. */
  count?: 1 | 2;
  hatch: Hatch;
}

export const TILE_ART: Record<string, TerrainArt> = {
  plains: { icon: "high-grass", hatch: "grass" },
  farmland: { icon: "wheat", hatch: "grass" },
  scrub: { icon: "dead-wood", hatch: "stipple" },
  forest: { icon: "pine-tree", hatch: "dots" },
  "forest-dense": { icon: "pine-tree", count: 2, hatch: "dots" },
  "forest-ancient": { icon: "oak", hatch: "dots" },
  hills: { icon: "hills", hatch: "arcs" },
  "hills-rocky": { icon: "stone-pile", hatch: "arcs" },
  mountains: { icon: "peaks", hatch: "diagonal" },
  "mountains-snow": { icon: "mountaintop", hatch: "diagonal" },
  volcano: { icon: "smoking-volcano", hatch: "diagonal" },
  swamp: { icon: "swamp", hatch: "marsh" },
  marsh: { icon: "reed", hatch: "marsh" },
  lake: { icon: "waves", hatch: "waves" },
  ocean: { icon: "big-wave", hatch: "waves" },
  coast: { icon: "waves", hatch: "waves" },
  desert: { icon: "cactus", hatch: "stipple" },
  dunes: { icon: "desert", hatch: "stipple" },
  tundra: { icon: "snowflake-2", hatch: "snow" },
  snowfield: { icon: "snowflake-2", count: 2, hatch: "snow" },
  village: { icon: "village", hatch: "cross" },
  town: { icon: "tower-flag", hatch: "cross" },
  ruins: { icon: "castle-ruins", hatch: "cross" },
  dungeon: { icon: "dungeon-gate", hatch: "cross" },
  // River tiles (migration 0022): painted art below; this is only the fallback.
  "river-plains": { icon: "waves", hatch: "grass" },
  "river-forest": { icon: "waves", hatch: "dots" },
  "river-hills": { icon: "waves", hatch: "arcs" },
  "river-mountains": { icon: "waves", hatch: "diagonal" },
  "river-swamp": { icon: "waves", hatch: "marsh" },
  "river-desert": { icon: "waves", hatch: "stipple" },
  "river-end-plains": { icon: "waves", hatch: "grass" },
  "river-end-forest": { icon: "waves", hatch: "dots" },
  "river-end-swamp": { icon: "waves", hatch: "marsh" },
  "river-end-desert": { icon: "waves", hatch: "stipple" },
};

/** Painted art for built-in tiles, by tile key: 256px pointy-top hexes (radius 106px,
 *  centred) on a transparent canvas. */
export const TILE_IMAGES: Record<string, string> = Object.fromEntries(
  Object.entries(import.meta.glob<string>("./tiles/*.webp", { eager: true, query: "?url", import: "default" })).map(
    ([path, url]) => [path.slice("./tiles/".length, -".webp".length), url],
  ),
);
/** Hex radius inside a tile image, as a fraction of half the image's width. */
export const TILE_IMAGE_HEX = 106 / 128;

export const CATEGORY_ART: Record<string, TerrainArt> = {
  Plains: TILE_ART.plains,
  Forest: TILE_ART.forest,
  Hills: TILE_ART.hills,
  Mountains: TILE_ART.mountains,
  Swamp: TILE_ART.swamp,
  Water: TILE_ART.lake,
  Desert: TILE_ART.desert,
  Tundra: TILE_ART.tundra,
  Special: { icon: "stone-tower", hatch: "cross" },
  River: { icon: "waves", hatch: "waves" },
};

/** Art for a tile with no uploaded image. A custom tile with its own glyph keeps the
 *  glyph and only borrows its category's texture. */
export function terrainArt(t: Pick<Tile, "key" | "category" | "glyph" | "campaign_id">): {
  hatch: Hatch | null;
  icon: GameIcon | null;
  count: 1 | 2;
  image: string | null;
} {
  const image = t.campaign_id === null ? (TILE_IMAGES[t.key] ?? null) : null;
  if (image) return { hatch: null, icon: null, count: 1, image };
  const own = t.campaign_id === null ? TILE_ART[t.key] : undefined;
  if (own) return { hatch: own.hatch, icon: own.icon, count: own.count ?? 1, image: null };
  const cat = CATEGORY_ART[t.category];
  return { hatch: cat?.hatch ?? null, icon: t.glyph || !cat ? null : cat.icon, count: 1, image: null };
}

export const MARKER_ART: Record<Marker["kind"], GameIcon> = {
  settlement: "village",
  dungeon: "dungeon-gate",
  landmark: "stone-tower",
  poi: "position-marker",
  party: "campfire",
};

/** How much of a tile's colour shows through the theme's map colour (see terrainFill).
 *  Mirrored as --map-wash in index.css; a test keeps the two in step. */
export const MAP_WASH = { light: 0.65, dark: 0.55 } as const;
/** The umber that deepens tile colours before they meet the theme. */
export const TERRAIN_SHADE = "#3a3026";
