import type { Marker } from "../lib/types";
import type { GameIcon } from "./gameIcons.generated";

/** The symbols a DM can give a marker. Each belongs to one marker kind (which decides the
 *  frame drawn round it) and has a scale, so a city reads bigger than a hamlet at a glance.
 *  The ids are mirrored in backend/app/modules/maps/symbols.py; a test keeps the two in step. */
export interface MarkerSymbol {
  icon: GameIcon;
  label: string;
  kind: Exclude<Marker["kind"], "party">;
  /** Size relative to an ordinary marker (1). */
  scale: number;
}

export const MARKER_SYMBOLS = {
  // Settlements, largest first.
  capital: { icon: "medieval-gate", label: "Capital", kind: "settlement", scale: 1.6 },
  city: { icon: "medieval-gate", label: "City", kind: "settlement", scale: 1.4 },
  town: { icon: "village", label: "Town", kind: "settlement", scale: 1.2 },
  port: { icon: "anchor", label: "Port town", kind: "settlement", scale: 1.2 },
  keep: { icon: "tower-flag", label: "Castle or keep", kind: "settlement", scale: 1.2 },
  village: { icon: "house", label: "Village", kind: "settlement", scale: 1 },
  fishing_village: { icon: "fishing-boat", label: "Fishing village", kind: "settlement", scale: 1 },
  hamlet: { icon: "wood-cabin", label: "Hamlet", kind: "settlement", scale: 0.85 },
  outpost: { icon: "watchtower", label: "Outpost or fort", kind: "settlement", scale: 0.9 },
  nomad_camp: { icon: "tipi", label: "Nomad camp", kind: "settlement", scale: 0.9 },
  farmstead: { icon: "barn", label: "Farmstead", kind: "settlement", scale: 0.8 },
  camp: { icon: "camping-tent", label: "Camp", kind: "settlement", scale: 0.8 },
  // Dungeons, lairs and dangerous places.
  dungeon: { icon: "dungeon-gate", label: "Dungeon", kind: "dungeon", scale: 1 },
  cave: { icon: "cave-entrance", label: "Cave", kind: "dungeon", scale: 1 },
  den: { icon: "wolf-head", label: "Beast den", kind: "dungeon", scale: 1 },
  dragon_lair: { icon: "dragon-head", label: "Dragon lair", kind: "dungeon", scale: 1.2 },
  spider_nest: { icon: "spider-web", label: "Spider nest", kind: "dungeon", scale: 1 },
  monster_nest: { icon: "egg-clutch", label: "Monster nest", kind: "dungeon", scale: 1 },
  warren: { icon: "goblin-head", label: "Goblin warren", kind: "dungeon", scale: 1 },
  giant_lair: { icon: "ogre", label: "Ogre or giant lair", kind: "dungeon", scale: 1.1 },
  bandit_hideout: { icon: "skull-crossed-bones", label: "Bandit hideout", kind: "dungeon", scale: 1 },
  mine: { icon: "mine-wagon", label: "Mine", kind: "dungeon", scale: 1 },
  tomb: { icon: "coffin", label: "Tomb or crypt", kind: "dungeon", scale: 1 },
  graveyard: { icon: "graveyard", label: "Graveyard", kind: "dungeon", scale: 1 },
  labyrinth: { icon: "maze", label: "Labyrinth", kind: "dungeon", scale: 1 },
  ruins: { icon: "castle-ruins", label: "Ruined castle", kind: "dungeon", scale: 1 },
  ancient_ruins: { icon: "ancient-ruins", label: "Ancient ruins", kind: "dungeon", scale: 1 },
  ruined_tower: { icon: "tower-fall", label: "Ruined tower", kind: "dungeon", scale: 1 },
  dark_tower: { icon: "evil-tower", label: "Dark tower", kind: "dungeon", scale: 1.1 },
  shipwreck: { icon: "ship-wreck", label: "Shipwreck", kind: "dungeon", scale: 1 },
  // Landmarks and holy places.
  tower: { icon: "stone-tower", label: "Tower", kind: "landmark", scale: 1 },
  temple: { icon: "church", label: "Temple", kind: "landmark", scale: 1 },
  shrine: { icon: "temple-gate", label: "Shrine", kind: "landmark", scale: 0.9 },
  monument: { icon: "obelisk", label: "Monument", kind: "landmark", scale: 0.9 },
  standing_stones: { icon: "dolmen", label: "Standing stones", kind: "landmark", scale: 0.9 },
  totem: { icon: "totem", label: "Totem", kind: "landmark", scale: 0.9 },
  portal: { icon: "portal", label: "Portal", kind: "landmark", scale: 1 },
  fey_ring: { icon: "mushrooms", label: "Fey ring", kind: "landmark", scale: 0.9 },
  witch_hut: { icon: "mushroom-house", label: "Witch or fey hut", kind: "landmark", scale: 0.9 },
  ley_crystal: { icon: "crystal-cluster", label: "Crystal or ley node", kind: "landmark", scale: 0.9 },
  battlefield: { icon: "crossed-swords", label: "Battlefield", kind: "landmark", scale: 0.9 },
  bridge: { icon: "stone-bridge", label: "Bridge", kind: "landmark", scale: 0.9 },
  lighthouse: { icon: "lighthouse", label: "Lighthouse", kind: "landmark", scale: 0.9 },
  inn: { icon: "tavern-sign", label: "Inn or tavern", kind: "landmark", scale: 0.9 },
  mill: { icon: "windmill", label: "Mill", kind: "landmark", scale: 0.9 },
  well: { icon: "well", label: "Well or spring", kind: "landmark", scale: 0.85 },
  oasis: { icon: "oasis", label: "Oasis", kind: "landmark", scale: 0.9 },
  waypost: { icon: "direction-sign", label: "Crossroads", kind: "landmark", scale: 0.85 },
  // Anything else.
  poi: { icon: "position-marker", label: "Point of interest", kind: "poi", scale: 1 },
  treasure: { icon: "chest", label: "Treasure", kind: "poi", scale: 0.9 },
} as const satisfies Record<string, MarkerSymbol>;

export type MarkerSymbolId = keyof typeof MARKER_SYMBOLS;

/** Symbol picker groups, in the order the picker shows them. */
export const SYMBOL_GROUPS: { kind: MarkerSymbol["kind"]; label: string }[] = [
  { kind: "settlement", label: "Settlements" },
  { kind: "dungeon", label: "Dungeons and lairs" },
  { kind: "landmark", label: "Landmarks" },
  { kind: "poi", label: "Other" },
];

/** The icon for a marker kind with no symbol: markers made before symbols existed. */
export const MARKER_ART: Record<Marker["kind"], GameIcon> = {
  settlement: "village",
  dungeon: "dungeon-gate",
  landmark: "stone-tower",
  poi: "position-marker",
  party: "campfire",
};

/** How to draw a marker: its icon, size, frame and the word for what it is. */
export function markerLook(m: Pick<Marker, "kind" | "symbol">): {
  icon: GameIcon;
  scale: number;
  label: string;
  frame: "round" | "diamond" | "party";
  capital: boolean;
} {
  const sym = m.symbol ? (MARKER_SYMBOLS as Record<string, MarkerSymbol>)[m.symbol] : undefined;
  const kind = m.kind;
  return {
    icon: sym?.icon ?? MARKER_ART[kind] ?? "position-marker",
    scale: sym?.scale ?? 1,
    label: sym?.label ?? KIND_LABEL[kind] ?? "Marker",
    frame: kind === "party" ? "party" : kind === "dungeon" ? "diamond" : "round",
    capital: m.symbol === "capital",
  };
}

export const KIND_LABEL: Record<Marker["kind"], string> = {
  poi: "Point of interest",
  settlement: "Settlement",
  dungeon: "Dungeon",
  landmark: "Landmark",
  party: "Party",
};
