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
  city: { icon: "medieval-gate", label: "Walled city", kind: "settlement", scale: 1.4 },
  town: { icon: "village", label: "Town", kind: "settlement", scale: 1.2 },
  port: { icon: "anchor", label: "Harbour town", kind: "settlement", scale: 1.2 },
  keep: { icon: "tower-flag", label: "Castle or keep", kind: "settlement", scale: 1.2 },
  village: { icon: "house", label: "Village", kind: "settlement", scale: 1 },
  fishing_village: { icon: "fishing-boat", label: "Fishing village", kind: "settlement", scale: 1 },
  hamlet: { icon: "wood-cabin", label: "Farming hamlet", kind: "settlement", scale: 0.85 },
  outpost: { icon: "hill-fort", label: "Border outpost", kind: "settlement", scale: 0.9 },
  nomad_camp: { icon: "tipi", label: "Nomad camp", kind: "settlement", scale: 0.9 },
  farmstead: { icon: "barn", label: "Farmstead", kind: "settlement", scale: 0.8 },
  camp: { icon: "camping-tent", label: "Camp", kind: "settlement", scale: 0.8 },
  fortress: { icon: "castle", label: "Stone fortress", kind: "settlement", scale: 1.3 },
  fort: { icon: "military-fort", label: "Military fort", kind: "settlement", scale: 1 },
  watchtower: { icon: "watchtower", label: "Watchtower", kind: "settlement", scale: 0.85 },
  trading_post: { icon: "trade", label: "Trading post", kind: "settlement", scale: 0.9 },
  caravanserai: { icon: "camel", label: "Caravanserai", kind: "settlement", scale: 0.9 },
  mining_town: { icon: "gold-mine", label: "Mining settlement", kind: "settlement", scale: 0.9 },
  lumber_camp: { icon: "axe-in-stump", label: "Lumber camp", kind: "settlement", scale: 0.8 },
  // Dungeons, lairs and dangerous places.
  dungeon: { icon: "dungeon-gate", label: "Dungeon", kind: "dungeon", scale: 1 },
  cave: { icon: "cave-entrance", label: "Cave", kind: "dungeon", scale: 1 },
  den: { icon: "wolf-head", label: "Monster or beast den", kind: "dungeon", scale: 1 },
  dragon_lair: { icon: "dragon-head", label: "Dragon lair", kind: "dungeon", scale: 1.2 },
  spider_nest: { icon: "spider-web", label: "Spider nest", kind: "dungeon", scale: 1 },
  monster_nest: { icon: "egg-clutch", label: "Monster nest", kind: "dungeon", scale: 1 },
  warren: { icon: "goblin-head", label: "Goblin camp or warren", kind: "dungeon", scale: 1 },
  giant_lair: { icon: "ogre", label: "Ogre or giant lair", kind: "dungeon", scale: 1.1 },
  bandit_hideout: { icon: "skull-crossed-bones", label: "Bandit camp or hideout", kind: "dungeon", scale: 1 },
  mine: { icon: "mine-wagon", label: "Mine or abandoned mine", kind: "dungeon", scale: 1 },
  tomb: { icon: "coffin", label: "Tomb or crypt", kind: "dungeon", scale: 1 },
  graveyard: { icon: "graveyard", label: "Graveyard", kind: "dungeon", scale: 1 },
  labyrinth: { icon: "maze", label: "Labyrinth", kind: "dungeon", scale: 1 },
  ruins: { icon: "castle-ruins", label: "Ruined castle", kind: "dungeon", scale: 1 },
  ancient_ruins: { icon: "ancient-ruins", label: "Ancient ruins", kind: "dungeon", scale: 1 },
  ruined_tower: { icon: "tower-fall", label: "Ruined tower", kind: "dungeon", scale: 1 },
  dark_tower: { icon: "evil-tower", label: "Dark tower", kind: "dungeon", scale: 1.1 },
  shipwreck: { icon: "ship-wreck", label: "Shipwreck", kind: "dungeon", scale: 1 },
  burial_mound: { icon: "grave-flowers", label: "Burial mound", kind: "dungeon", scale: 0.9 },
  necropolis: { icon: "crypt-entrance", label: "Necropolis", kind: "dungeon", scale: 1.2 },
  orc_stronghold: { icon: "orc-head", label: "Orc stronghold", kind: "dungeon", scale: 1.1 },
  cult_hideout: { icon: "warlock-hood", label: "Cultist hideout", kind: "dungeon", scale: 1 },
  haunted_house: { icon: "spooky-house", label: "Haunted mansion", kind: "dungeon", scale: 1 },
  abandoned_village: { icon: "broken-wall", label: "Abandoned village", kind: "dungeon", scale: 1 },
  airship_wreck: { icon: "air-balloon", label: "Crashed airship", kind: "dungeon", scale: 1 },
  vault: { icon: "locked-fortress", label: "Treasure vault", kind: "dungeon", scale: 1 },
  // Landmarks and holy places.
  tower: { icon: "stone-tower", label: "Tower", kind: "landmark", scale: 1 },
  temple: { icon: "church", label: "Temple", kind: "landmark", scale: 1 },
  shrine: { icon: "temple-gate", label: "Shrine", kind: "landmark", scale: 0.9 },
  monument: { icon: "obelisk", label: "Obelisk or monument", kind: "landmark", scale: 0.9 },
  standing_stones: { icon: "dolmen", label: "Standing stones", kind: "landmark", scale: 0.9 },
  totem: { icon: "totem", label: "Totem", kind: "landmark", scale: 0.9 },
  portal: { icon: "portal", label: "Magical portal", kind: "landmark", scale: 1 },
  fey_ring: { icon: "mushrooms", label: "Fey ring", kind: "landmark", scale: 0.9 },
  witch_hut: { icon: "mushroom-house", label: "Witch or fey hut", kind: "landmark", scale: 0.9 },
  ley_crystal: { icon: "crystal-cluster", label: "Crystal formation", kind: "landmark", scale: 0.9 },
  battlefield: { icon: "crossed-swords", label: "Battlefield", kind: "landmark", scale: 0.9 },
  bridge: { icon: "stone-bridge", label: "Bridge", kind: "landmark", scale: 0.9 },
  lighthouse: { icon: "lighthouse", label: "Lighthouse", kind: "landmark", scale: 0.9 },
  inn: { icon: "tavern-sign", label: "Inn or tavern", kind: "landmark", scale: 0.9 },
  mill: { icon: "windmill", label: "Mill", kind: "landmark", scale: 0.9 },
  well: { icon: "well", label: "Well", kind: "landmark", scale: 0.85 },
  oasis: { icon: "oasis", label: "Oasis", kind: "landmark", scale: 0.9 },
  waypost: { icon: "direction-sign", label: "Crossroads", kind: "landmark", scale: 0.85 },
  // Magic and worship.
  wizard_tower: { icon: "wizard-staff", label: "Wizard's tower", kind: "landmark", scale: 1 },
  academy: { icon: "spell-book", label: "Arcane academy", kind: "landmark", scale: 1.1 },
  observatory: { icon: "observatory", label: "Magical observatory", kind: "landmark", scale: 1 },
  arcane_lab: { icon: "fizzing-flask", label: "Arcane laboratory", kind: "landmark", scale: 0.9 },
  ley_nexus: { icon: "magic-swirl", label: "Ley line nexus", kind: "landmark", scale: 1 },
  fey_gate: { icon: "magic-gate", label: "Feywild gateway", kind: "landmark", scale: 1 },
  enchanted_shrine: { icon: "crystal-shrine", label: "Enchanted shrine", kind: "landmark", scale: 0.9 },
  ancient_temple: { icon: "greek-temple", label: "Ancient temple", kind: "landmark", scale: 1 },
  monastery: { icon: "byzantin-temple", label: "Monastery", kind: "landmark", scale: 1 },
  abbey: { icon: "viking-church", label: "Abbey", kind: "landmark", scale: 1 },
  cathedral: { icon: "saint-basil-cathedral", label: "Cathedral", kind: "landmark", scale: 1.1 },
  sacred_grove: { icon: "circle-forest", label: "Sacred grove", kind: "landmark", scale: 0.9 },
  altar: { icon: "star-altar", label: "Ancient altar", kind: "landmark", scale: 0.9 },
  // Natural wonders.
  waterfall: { icon: "waterfall", label: "Waterfall", kind: "landmark", scale: 0.9 },
  spring: { icon: "fountain", label: "Natural spring", kind: "landmark", scale: 0.85 },
  hot_springs: { icon: "steam", label: "Hot springs", kind: "landmark", scale: 0.9 },
  sinkhole: { icon: "hole", label: "Sinkhole", kind: "landmark", scale: 0.9 },
  great_tree: { icon: "beech", label: "Giant ancient tree", kind: "landmark", scale: 1.1 },
  meteor_site: { icon: "meteor-impact", label: "Meteor impact site", kind: "landmark", scale: 1 },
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
