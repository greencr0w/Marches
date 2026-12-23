// Which game-icon stands for what in the interface (the map's own symbols are in markers.ts).
import type { GameIcon } from "./gameIcons.generated";

const CLASS_ICONS: [RegExp, GameIcon][] = [
  [/artificer|tinker|engineer/i, "cog"],
  [/barbarian|berserk/i, "battle-axe"],
  [/bard|skald/i, "lyre"],
  [/cleric|priest/i, "holy-symbol"],
  [/druid|shaman/i, "oak-leaf"],
  [/fighter|warrior|knight/i, "broadsword"],
  [/monk/i, "fist"],
  [/paladin/i, "checked-shield"],
  [/ranger|hunter|scout/i, "bow-arrow"],
  [/rogue|thief|assassin/i, "hood"],
  [/sorcerer|sorceress/i, "magic-swirl"],
  [/warlock|witch/i, "warlock-hood"],
  [/wizard|mage/i, "wizard-face"],
];

/** Classes are free text ("Ranger 3 / Rogue 2"), so the first one named wins. */
export function classIcon(cls?: string): GameIcon | null {
  if (!cls) return null;
  let best: [number, GameIcon] | null = null;
  for (const [re, icon] of CLASS_ICONS) {
    const at = cls.search(re);
    if (at >= 0 && (!best || at < best[0])) best = [at, icon];
  }
  return best?.[1] ?? null;
}

const ITEM_ICONS: [RegExp, GameIcon][] = [
  [/potion|elixir|poison/i, "potion-ball"],
  [/scroll|book|tome/i, "scroll-quill"],
  [/weapon|sword|bow|ammun/i, "broadsword"],
  [/armou?r|shield/i, "breastplate"],
  [/wondrous|ring|wand|staff|rod|magic/i, "gem-pendant"],
  [/tool|kit/i, "anvil"],
  [/treasure|gem|art/i, "chest"],
  [/trade|good/i, "swap-bag"],
];

export const itemIcon = (category: string): GameIcon => ITEM_ICONS.find(([re]) => re.test(category))?.[1] ?? "knapsack";

export const WIKI_ICONS: Record<string, GameIcon> = {
  npc: "person",
  place: "medieval-gate",
  faction: "black-flag",
  item: "gem-pendant",
  lore: "open-book",
  timeline: "hourglass",
  folder: "knapsack",
};
