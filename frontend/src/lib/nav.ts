import type { GameIcon } from "../art/gameIcons.generated";

export interface NavItem {
  /** Path after /c/<campaign>/; "" is the dashboard. */
  to: string;
  label: string;
  icon: GameIcon;
  dmOnly?: boolean;
}

/** The campaign menu, grouped by what someone came to do. */
export const NAV: { title: string | null; items: NavItem[] }[] = [
  {
    title: null,
    items: [
      { to: "", label: "Dashboard", icon: "campfire" },
      { to: "catchup", label: "Catch up", icon: "sunrise" },
    ],
  },
  {
    title: "Play",
    items: [
      { to: "adventures", label: "Adventures", icon: "crossed-swords" },
      { to: "characters", label: "Characters", icon: "three-friends" },
      { to: "market", label: "Market", icon: "swap-bag" },
    ],
  },
  {
    title: "World",
    items: [
      { to: "map", label: "World map", icon: "treasure-map" },
      { to: "hubs", label: "Hubs", icon: "medieval-gate" },
      { to: "factions", label: "Factions", icon: "black-flag" },
      { to: "journal", label: "Chronicle", icon: "quill-ink" },
      { to: "wiki", label: "Wiki", icon: "open-book" },
    ],
  },
  {
    title: "Table",
    items: [
      { to: "tables", label: "Tables", icon: "rolling-dices", dmOnly: true },
      { to: "stats", label: "Stats", icon: "histogram" },
      { to: "safety", label: "Safety", icon: "checked-shield" },
      { to: "members", label: "Members", icon: "conversation" },
    ],
  },
];
