// Woodcut terrain art for the hex map. Built-in tiles (seeded in migration 0002) get art
// by key; custom tiles without an uploaded image fall back to their category's art, and
// tiles in an unknown category keep their glyph. Built-in tiles with a painted image in
// ./tiles (named by tile key) show that instead of the woodcut texture and icon.
import type { Tile } from "../lib/types";
import type { GameIcon } from "./gameIcons.generated";

/** Engraved texture laid over the hex fill. Patterns live in MapArtDefs. */
export type Hatch = "grass" | "dots" | "arcs" | "diagonal" | "marsh" | "waves" | "stipple" | "cross" | "snow";

export interface TerrainArt {
  /** Left out on tiles whose drawn features (a river, a road) say it all. */
  icon?: GameIcon;
  /** 2 = a pair of smaller icons, for dense or busy terrain. */
  count?: 1 | 2;
  hatch: Hatch;
  features?: TileFeatures;
  /** A painted tile (by key) to use as the ground under the features, so a river through
   *  grassland matches the painted grassland around it. Its icon is then left off. */
  base?: string;
}

/** Hex edges, counted clockwise: on a pointy-top map 0 is east (then south-east, south-west,
 *  west, north-west, north-east); on a flat-top map 0 is south-east. Painting a tile turned
 *  by n steps turns its edges by n too, so a river leaving edge 0 meets the river of the
 *  neighbour on that side once both tiles are turned to face each other. */
export type Edge = 0 | 1 | 2 | 3 | 4 | 5;

/** Linear features drawn edge to edge over the woodcut, so they join up across hexes. */
export interface TileFeatures {
  river?: Edge[];
  road?: Edge[];
  roadStyle?: "dirt" | "stone" | "trail";
  /** A canyon or ravine running between these edges. */
  chasm?: Edge[];
  chasmWidth?: "wide" | "narrow";
  /** Open water on these (adjacent) sides, with a shoreline across the hex. */
  sea?: Edge[];
  /** A cliff line from one edge to another. */
  cliff?: [Edge, Edge];
  /** Still water in the middle of the hex. */
  pool?: "small" | "large";
  /** Something drawn where the features meet. */
  mark?: "bridge-stone" | "bridge-wood" | "ford" | "ferry" | "falls" | "rapids" | "spring" | "delta" | "estuary";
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
  // River tiles (migration 0024): painted art below; this is only the fallback.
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
  // Tiles added in migration 0029. Biomes:
  rainforest: { icon: "palm-tree", count: 2, hatch: "dots" },
  "jungle-dense": { icon: "jungle", hatch: "dots" },
  "jungle-ancient": { icon: "tree-roots", hatch: "dots" },
  bamboo: { icon: "bamboo", hatch: "grass" },
  "jungle-overgrown": { icon: "vines", hatch: "dots" },
  "forest-fey": { icon: "fairy", hatch: "dots" },
  "forest-mushroom": { icon: "mushrooms-cluster", hatch: "dots" },
  "forest-crystal": { icon: "crystal-growth", hatch: "diagonal" },
  "forest-corrupted": { icon: "evil-tree", hatch: "dots" },
  "flower-meadow": { icon: "flower-twirl", hatch: "grass" },
  "desert-redrock": { icon: "falling-rocks", hatch: "stipple" },
  badlands: { icon: "desert-skull", hatch: "arcs" },
  mesas: { icon: "stone-stack", hatch: "diagonal" },
  "salt-flats": { icon: "crystal-shine", hatch: "stipple" },
  "coast-cliffs": { icon: "sea-cliff", hatch: "arcs", features: { sea: [5, 0, 1], cliff: [4, 2] }, base: "hills-rocky" },
  beach: { icon: "wave-crest", hatch: "stipple", features: { sea: [5, 0, 1] }, base: "desert" },
  "coast-rocky": { icon: "falling-rocks", hatch: "stipple", features: { sea: [5, 0, 1] }, base: "hills-rocky" },
  "coral-reef": { icon: "coral", hatch: "waves" },
  caverns: { icon: "stalagtite", hatch: "stipple" },
  "caverns-crystal": { icon: "crystal-cluster", hatch: "stipple" },
  "forest-fungal": { icon: "mushroom-gills", count: 2, hatch: "stipple" },
  underdark: { icon: "hanging-spider", hatch: "cross" },
  "wasteland-cursed": { icon: "broken-skull", hatch: "stipple" },
  "ash-fields": { icon: "burning-embers", hatch: "stipple" },
  "moor-haunted": { icon: "ghost", hatch: "marsh" },
  // Landforms.
  canyon: { hatch: "arcs", features: { chasm: [0, 3], chasmWidth: "wide" }, base: "desert" },
  ravine: { hatch: "arcs", features: { chasm: [0, 3], chasmWidth: "narrow" }, base: "hills" },
  gorge: { hatch: "arcs", features: { chasm: [0, 3], chasmWidth: "wide", river: [0, 3] }, base: "hills-rocky" },
  plateau: { icon: "mountains", hatch: "arcs" },
  "mountain-pass": { hatch: "diagonal", features: { road: [0, 3], roadStyle: "trail", cliff: [4, 5] }, base: "hills-rocky" },
  "mountain-crater": { icon: "volcano", hatch: "diagonal" },
  glacier: { icon: "frozen-block", hatch: "snow" },
  "ice-field": { icon: "ice-cubes", hatch: "snow" },
  "cliff-edge": { hatch: "arcs", features: { cliff: [4, 1] }, base: "hills-rocky" },
  "coast-sea-caves": { icon: "underground-cave", hatch: "arcs", features: { sea: [5, 0, 1], cliff: [4, 2] } },
  rapids: { hatch: "grass", features: { river: [0, 3], mark: "rapids" }, base: "plains" },
  "river-fork": { hatch: "grass", features: { river: [1, 3, 5] }, base: "plains" },
  "river-delta": { hatch: "marsh", features: { river: [3], sea: [5, 0, 1], mark: "delta" }, base: "marsh" },
  "river-mouth": { hatch: "grass", features: { river: [3, 0], sea: [0] }, base: "plains" },
  "underground-lake": { hatch: "stipple", features: { pool: "large" } },
  "crater-lake": { hatch: "diagonal", features: { pool: "large" }, base: "volcano" },
  // Roads, bridges and travel.
  "road-straight": { hatch: "grass", features: { road: [0, 3] }, base: "plains" },
  "road-curve": { hatch: "grass", features: { road: [0, 2] }, base: "plains" },
  "road-stone": { hatch: "grass", features: { road: [0, 3], roadStyle: "stone" }, base: "plains" },
  "road-crossroads": { hatch: "grass", features: { road: [0, 1, 3, 4] }, base: "plains" },
  "road-junction": { hatch: "grass", features: { road: [0, 2, 4] }, base: "plains" },
  "bridge-stone": { hatch: "grass", features: { river: [1, 4], road: [0, 3], roadStyle: "stone", mark: "bridge-stone" }, base: "plains" },
  "bridge-wood": { hatch: "grass", features: { river: [1, 4], road: [0, 3], mark: "bridge-wood" }, base: "plains" },
  "river-ford": { hatch: "grass", features: { river: [1, 4], road: [0, 3], mark: "ford" }, base: "plains" },
  "forest-trail": { hatch: "dots", features: { road: [0, 3], roadStyle: "trail" }, base: "forest" },
  "mountain-road": { hatch: "diagonal", features: { road: [0, 2] }, base: "mountains" },
  // Rivers that meet the next hex.
  "river-straight": { hatch: "grass", features: { river: [0, 3] }, base: "plains" },
  "river-bend-gentle": { hatch: "grass", features: { river: [0, 2] }, base: "plains" },
  "river-bend-sharp": { hatch: "grass", features: { river: [0, 1] }, base: "plains" },
  "river-junction-3": { hatch: "grass", features: { river: [0, 3, 1] }, base: "plains" },
  "river-junction-4": { hatch: "grass", features: { river: [0, 1, 3, 4] }, base: "plains" },
  "river-source": { hatch: "grass", features: { river: [0], mark: "spring" }, base: "plains" },
  "river-waterfall": { hatch: "arcs", features: { river: [0, 3], mark: "falls" }, base: "hills" },
  "river-crossing": { hatch: "grass", features: { river: [0, 3], road: [1, 4], mark: "ferry" }, base: "plains" },
  "river-estuary": { hatch: "grass", features: { river: [3, 0], sea: [5, 0, 1], mark: "estuary" }, base: "plains" },
  "river-ending": { hatch: "grass", features: { river: [3], pool: "small" }, base: "plains" },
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
  Jungle: TILE_ART["jungle-dense"],
  Magical: TILE_ART["forest-fey"],
  Coast: { icon: "wave-crest", hatch: "waves" },
  Underground: TILE_ART.caverns,
  Wasteland: TILE_ART["wasteland-cursed"],
  Road: { icon: "direction-sign", hatch: "grass" },
};

/** Art for a tile with no uploaded image. A custom tile with its own glyph keeps the
 *  glyph and only borrows its category's texture. */
export function terrainArt(t: Pick<Tile, "key" | "category" | "glyph" | "campaign_id">): {
  hatch: Hatch | null;
  icon: GameIcon | null;
  count: 1 | 2;
  image: string | null;
  features: TileFeatures | null;
} {
  const image = t.campaign_id === null ? (TILE_IMAGES[t.key] ?? null) : null;
  if (image) return { hatch: null, icon: null, count: 1, image, features: null };
  const own = t.campaign_id === null ? TILE_ART[t.key] : undefined;
  const base = own?.base ? (TILE_IMAGES[own.base] ?? null) : null;
  if (own && base) return { hatch: null, icon: null, count: 1, image: base, features: own.features ?? null };
  if (own) return { hatch: own.hatch, icon: own.icon ?? null, count: own.count ?? 1, image: null, features: own.features ?? null };
  const cat = CATEGORY_ART[t.category];
  return { hatch: cat?.hatch ?? null, icon: t.glyph || !cat ? null : (cat.icon ?? null), count: 1, image: null, features: null };
}

/** How much of a tile's colour shows through the theme's map colour (see terrainFill).
 *  Mirrored as --map-wash in index.css; a test keeps the two in step. */
export const MAP_WASH = { light: 0.65, dark: 0.55 } as const;
/** The umber that deepens tile colours before they meet the theme. */
export const TERRAIN_SHADE = "#3a3026";
