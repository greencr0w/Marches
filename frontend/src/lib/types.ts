export type Role = "player" | "dm" | "admin";
export type Visibility = "unknown" | "revealed" | "dm_only";
/** Markers can also be known only to some characters. */
export type MarkerVisibility = Visibility | "known";

export interface User {
  id: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
  is_superuser: boolean;
  has_password: boolean;
}

export interface Campaign {
  id: string;
  name: string;
  description: string;
  ruleset_key: string;
  archived: boolean;
  my_role: Role;
  join_code: string | null;
  timezone: string;
  char_auto_approve: boolean;
  char_limit_per_player: number;
  default_starting_xp: number;
  default_starting_gold: number;
  signup_requires_approval: boolean;
  waitlist_policy: "fifo" | "fewest_recent";
  player_proposals: boolean;
  progression: "xp" | "milestone";
  stat_roll_formula: string;
  hp_rolls: boolean;
}

export interface Member {
  user_id: string;
  display_name: string;
  username: string;
  avatar_url: string | null;
  role: Role;
}

export interface AuditEntry {
  id: string;
  created_at: string;
  actor_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  data: Record<string, unknown>;
}

export interface MapSummary {
  id: string;
  campaign_id: string;
  name: string;
  /** "image" = an uploaded picture (regional map, city plan) with pins instead of hexes. */
  kind: "hex" | "image";
  orientation: "pointy" | "flat";
  hex_scale_miles: number;
  cols: number;
  rows: number;
  visible_to_players: boolean;
  image_id: string | null;
  image_width: number | null;
  image_height: number | null;
  /** The hex this map is a close-up of. Players only get it once that hex is revealed. */
  parent_map_id: string | null;
  parent_q: number | null;
  parent_r: number | null;
}

export interface Tile {
  id: string;
  campaign_id: string | null;
  key: string;
  name: string;
  category: string;
  color: string;
  glyph: string;
  image_id: string | null;
  dm_only: boolean;
}

export interface Cell {
  id: string;
  q: number;
  r: number;
  tile_id: string | null;
  rotation: number;
  visibility: Visibility;
  label: string;
  dm_notes: string | null;
  revealed_at: string | null;
}

export interface Marker {
  id: string;
  q: number;
  r: number;
  /** Position on a picture map, as fractions of its width and height. */
  x: number | null;
  y: number | null;
  kind: "settlement" | "dungeon" | "landmark" | "poi" | "party";
  /** What exactly it is (city, hamlet, cave...): an id in MARKER_SYMBOLS, or null for the kind's icon. */
  symbol: string | null;
  label: string;
  description: string;
  visibility: MarkerVisibility;
  /** "known" markers, for DMs: who knows where it is. */
  known_by?: string[];
  known_by_names?: string[];
  /** Links are null when the viewer couldn't open what they point at. */
  link_map_id: string | null;
  link_map_name: string | null;
  link_entry_id: string | null;
  link_entry_title: string | null;
  link_page_id: string | null;
  link_page_title: string | null;
}

/** A marker that links to a wiki page, for the page's "On the map" list. */
export interface MarkerPlace {
  id: string;
  label: string;
  kind: Marker["kind"];
  symbol: string | null;
  map_id: string;
  map_name: string;
  map_kind: MapSummary["kind"];
  q: number;
  r: number;
}

export interface MapView {
  map: MapSummary;
  is_dm_view: boolean;
  cells: Cell[];
  markers: Marker[];
}

export type EntryKind = "recollection" | "official" | "dm_private";
export type EntryStatus = "draft" | "submitted" | "approved" | "rejected";

export interface JournalEntry {
  id: string;
  campaign_id: string;
  kind: EntryKind;
  status: EntryStatus;
  title: string;
  body: string;
  session_date: string | null;
  author_id: string | null;
  author_name: string | null;
  review_note: string;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  hex_ids: string[];
  adventure_id: string | null;
  adventure_title: string | null;
  can_edit: boolean;
  can_review: boolean;
}

export type CharacterStatus = "pending" | "rejected" | "active" | "retired" | "deceased" | "missing";
export type AttrValue = string | number | boolean;

export interface Character {
  id: string;
  campaign_id: string;
  owner_id: string | null;
  owner_name: string | null;
  name: string;
  ancestry: string;
  char_class: string;
  background: string;
  biography: string;
  sheet_url: string;
  portrait_id: string | null;
  status: CharacterStatus;
  is_placeholder: boolean;
  starting_xp: number;
  starting_gold: number;
  xp: number;
  level: number;
  attributes: Record<string, AttrValue>;
  review_note: string;
  approved_at: string | null;
  created_at: string;
  can_edit: boolean;
  can_review: boolean;
  balances: Record<string, number> | null;
  location_hub_id?: string | null;
  location_hub_name?: string | null;
  sheet_provider: string;
  sheet_synced_at: string | null;
  sheet: SheetSnapshot | null;
  hidden_sections: SheetSection[];
  sheet_report: SheetReport | null;
  sheet_review: SheetReview | null;
}

export interface SheetChange {
  field: string;
  label: string;
  old: string | number | string[] | null;
  new: string | number | string[] | null;
  review: boolean;
}

export interface SheetReview {
  import_id: string;
  changes: SheetChange[];
  requested_at: string;
  by: string;
  player_supplied: boolean;
}

export interface SheetRefreshResult {
  result: "unchanged" | "applied" | "review" | "rejected";
  applied: SheetChange[];
  pending: SheetChange[];
  import_id: string | null;
}

export interface SheetHistoryEntry {
  id: string;
  created_at: string;
  method: "link" | "paste";
  status: "preview" | "applied" | "review" | "rejected" | "superseded" | "failed";
  by: string | null;
  changes: SheetChange[];
  error: string;
}

export type SheetSection = "abilities" | "combat" | "skills" | "coin" | "magic_items" | "spells" | "feats" | "biography" | "inventory";

/** An imported sheet. Other players get it without the sections its owner hid, so most parts can be missing. */
export interface SheetSnapshot {
  provider: string;
  external_id: string;
  url: string;
  fetched_at: string;
  name: string;
  ancestry: string;
  background: string;
  classes: { name: string; subclass: string; level: number }[];
  level: number;
  xp: number;
  abilities?: Partial<Record<"str" | "dex" | "con" | "int" | "wis" | "cha", number>>;
  hp_max?: number | null;
  ac?: number | null;
  ac_estimated?: boolean;
  speed?: number | null;
  currencies?: Record<string, number>;
  magic_items?: { name: string; rarity: string; attuned: boolean; equipped: boolean; homebrew: boolean }[];
  item_count?: number;
  spells?: SheetSpell[];
  feats?: string[];
  homebrew?: { kind: string; name: string }[];
  warnings?: string[];
  // Fuller sheet (December 2026). Sheets read before then lack these.
  gear?: SheetGear[];
  initiative?: number | null;
  proficiency_bonus?: number | null;
  saves?: Partial<Record<"str" | "dex" | "con" | "int" | "wis" | "cha", number>>;
  save_proficient?: string[];
  skills?: Record<string, number>;
  skill_prof?: Record<string, "half" | "proficient" | "expertise">;
  passives?: Partial<Record<"perception" | "investigation" | "insight", number>>;
  senses?: Record<string, number>;
  languages?: string[];
  proficiencies?: Partial<Record<"armor" | "weapons" | "tools", string[]>>;
  spell_slots?: Record<string, number>;
  pact_slots?: { level?: number; count?: number };
  features?: { name: string; source: string; level: number }[];
}

export interface SheetSpell {
  name: string;
  level: number;
  source?: string;
  prepared?: boolean;
  always?: boolean;
  school?: string;
  ritual?: boolean;
  concentration?: boolean;
}

export interface SheetGear {
  name: string;
  quantity: number;
  category: string;
  equipped: boolean;
  attuned: boolean;
  can_attune: boolean;
  magic: boolean;
  rarity: string;
  container: string;
  weight: number;
  cost_gp: number;
  homebrew: boolean;
}

/** The sheet's gear beside the Marches inventory (owner and DMs). */
export interface SheetGearView {
  lines: {
    name: string;
    sheet_quantity: number;
    category: string;
    magic: boolean;
    rarity: string;
    homebrew: boolean;
    item_id: string | null;
    held: number;
    short: number;
  }[];
  copied_at: string | null;
  can_copy: boolean;
}

export interface SheetReport {
  method: "link" | "paste";
  player_supplied: boolean;
  level: number;
  campaign_start_level: number;
  level_above_start: boolean;
  xp: number;
  gold: number;
  campaign_start_gold: number;
  gold_above_start: boolean;
  homebrew: { kind: string; name: string }[];
  magic_items: number;
  duplicates: { id: string; name: string; status: string }[];
  warnings: string[];
}

export interface SheetImport {
  id: string;
  provider: string;
  method: "link" | "paste";
  external_id: string;
  snapshot: SheetSnapshot;
  report: SheetReport;
  prefill: { name: string; ancestry: string; char_class: string; background: string; sheet_url: string; biography: string };
  portrait_id: string | null;
}

export interface SheetProvider {
  key: string;
  name: string;
  link_import: boolean;
}

export interface AttributeDef {
  id: string;
  key: string;
  label: string;
  kind: "text" | "number" | "select" | "boolean";
  options: string[];
  required: boolean;
  player_editable: boolean;
  position: number;
}

export interface AdventureFieldDef {
  id: string;
  key: string;
  label: string;
  kind: "text" | "number" | "select" | "boolean";
  options: string[];
  min_value: number | null;
  max_value: number | null;
  required: boolean;
  dm_only: boolean;
  filterable: boolean;
  position: number;
}

export interface Ruleset {
  key: string;
  name: string;
  xp_ladder: number[];
}

export interface Fairness {
  new_player: boolean;
  last_played: string | null;
  sessions_30d: number;
}

export type SignupStatus = "pending" | "confirmed" | "waitlisted" | "withdrawn" | "rejected" | "attended" | "no_show";

export interface Signup {
  id: string;
  user_id: string;
  user_name: string;
  character_id: string;
  character_name: string;
  character_level: number;
  portrait_id: string | null;
  status: SignupStatus;
  note: string;
  queued_at: string;
  waitlist_position: number | null;
  fairness: Fairness | null;
  can_withdraw: boolean;
  can_decide: boolean;
}

export type AdventureState = "draft" | "scheduled" | "open" | "full" | "completed" | "cancelled";

export interface Adventure {
  id: string;
  campaign_id: string;
  dm_id: string | null;
  dm_name: string | null;
  title: string;
  summary: string;
  starts_at: string | null;
  starts_at_local: string | null;
  ends_at: string | null;
  timezone: string;
  duration_minutes: number;
  min_players: number;
  max_players: number;
  level_min: number;
  level_max: number;
  start_hex_id: string | null;
  start_hex_label: string | null;
  destination: string;
  vtt_url: string;
  tags: string[];
  /** Values for the campaign's typed adventure fields. DM-only fields are left out for players. */
  attributes: Record<string, AttrValue>;
  status: "draft" | "open" | "completed" | "cancelled";
  state: AdventureState;
  publish_at: string | null;
  signup_mode: "auto" | "approval";
  cancelled_reason: string;
  confirmed: number;
  waitlisted: number;
  pending: number;
  my_signup: Signup | null;
  signups: Signup[] | null;
  can_manage: boolean;
  hub_id: string | null;
  hub_name: string | null;
  /** DMs only: every gate and whether players have met it. Empty for players. */
  prerequisites: Prereq[];
  gate_override: boolean;
  visible_to_players: boolean;
  /** Set when the adventure belongs to a repeating series. */
  series_id?: string | null;
  content_notes: string[];
  /** Standing needed to sign up. */
  rep_requirements?: { faction_id: string; min: number; label: string }[];
  world_day?: number | null;
  /** The in-world date it happened on, in the campaign's world calendar. */
  world_date?: string | null;
  /** Content notes that match one of the viewer's own lines. */
  my_line_matches: string[];
}

export type PrereqKind = "hex" | "hub" | "rumour" | "quest" | "quest_done";

export interface Prereq {
  kind: PrereqKind;
  id: string;
  label: string;
  met: boolean;
}

export interface Hub {
  id: string;
  campaign_id: string;
  name: string;
  summary: string;
  image_id: string | null;
  hex_id: string | null;
  hex_label: string | null;
  map_id: string | null;
  discovered: boolean;
  discovered_at: string | null;
  dms: { user_id: string; name: string }[];
  open_adventures: number;
  known_leads: number;
  wiki_page_id: string | null;
  wiki_page_title: string | null;
  dm_notes: string;
  discover_with_hex: boolean;
  can_manage: boolean;
}

export interface HubPage {
  id: string;
  title: string;
  page_type: string;
  summary: string;
  relation: "hub" | "links_from_hub" | "about_hub" | "about_hex";
}

export type OutcomeKind = "hex_revealed" | "hub_discovered" | "lead_known" | "quest_status" | "npc_met";

/** Something a session changed in the world, recorded by its DM. */
export interface Outcome {
  id: string;
  kind: OutcomeKind;
  target_id: string;
  label: string;
  detail: string;
  map_id: string | null;
  created_at: string;
}

export interface Lead {
  id: string;
  campaign_id: string;
  hub_id: string | null;
  hub_name: string | null;
  kind: "quest" | "rumour";
  title: string;
  body: string;
  status: "open" | "completed" | "failed";
  known: boolean;
  known_at: string | null;
  dm_notes: string;
  can_manage: boolean;
}

export interface Notification {
  id: string;
  created_at: string;
  campaign_id: string | null;
  kind: string;
  text: string;
  link: string;
  read_at: string | null;
}

export interface AvailabilityView {
  timezone: string;
  mine: number[];
  heatmap: number[];
  respondents: number;
}

export interface Currency {
  id: string;
  key: string;
  name: string;
  system: boolean;
  transferable: boolean;
  reset_period: "none" | "weekly" | "monthly";
  reset_to: number;
  last_reset_at: string | null;
}

export interface LedgerEntry {
  id: string;
  created_at: string;
  character_id: string;
  character_name: string;
  currency: string;
  amount: number;
  kind: "reward" | "manual" | "correction" | "transfer" | "reset" | "purchase" | "sale" | "trade" | "loot" | "downtime";
  reason: string;
  author_name: string | null;
  adventure_id: string | null;
  adventure_title: string | null;
  corrects_id: string | null;
  corrected: boolean;
  /** Part of an item hand-out, purchase or trade: reversed from the inventory, not corrected here. */
  economy: boolean;
}

export interface Ledger {
  balances: Record<string, number>;
  entries: LedgerEntry[];
}

export interface BalanceRow {
  character_id: string;
  character_name: string;
  owner_name: string | null;
  level: number;
  balances: Record<string, number>;
}

export type SketchStatus = "draft" | "submitted" | "accepted" | "rejected";

/** Player cartography: a route or a suspected site, kept apart from DM-confirmed map data. */
export interface Sketch {
  id: string;
  map_id: string;
  kind: "route" | "site";
  label: string;
  note: string;
  points: [number, number][];
  status: SketchStatus;
  author_id: string | null;
  author_name: string;
  mine: boolean;
  review_note: string;
  reviewed_at: string | null;
  created_at: string;
}

// ---- economy ----------------------------------------------------------------

export interface Item {
  id: string;
  name: string;
  category: string;
  rarity: string;
  description: string;
  value: number;
  value_currency: string;
  attunement: boolean;
  consumable: boolean;
  dm_only: boolean;
  archived: boolean;
}

export interface InvEntry {
  id: string;
  created_at: string;
  item_id: string;
  item_name: string;
  quantity: number;
  kind: string;
  reason: string;
  author_name: string | null;
}

export type TxnKind = "grant" | "loot" | "remove" | "use" | "purchase" | "sale" | "trade" | "downtime" | "reversal";

export interface Txn {
  id: string;
  created_at: string;
  kind: TxnKind;
  summary: string;
  author_name: string | null;
  character_id: string | null;
  adventure_id: string | null;
  reversed: boolean;
  reverses_id: string | null;
  items: InvEntry[];
  money: Record<string, number>;
}

export interface Inventory {
  holdings: { item: Item; quantity: number }[];
  history: Txn[];
}

export interface LootLine {
  id?: string;
  item_id: string | null;
  item_name?: string | null;
  currency: string | null;
  min_qty: number;
  max_qty: number;
  weight: number;
  always: boolean;
}

export interface LootTable {
  id: string;
  name: string;
  description: string;
  rolls: number;
  lines: LootLine[];
}

export interface LootRoll {
  items: { item_id: string; quantity: number }[];
  currencies: Record<string, number>;
}

export type WikiPageType = "npc" | "place" | "faction" | "item" | "lore" | "folder" | "timeline";

export interface WikiEvent {
  id: string;
  date: string;
  /** Exact day in the world calendar, if one was picked. */
  day?: number | null;
  day_label?: string | null;
  title: string;
  text: string;
  edit_text: string | null;
  dm_only: boolean;
}
export type WikiVisibility = "draft" | "dm" | "players" | "known";

export interface WikiSummary {
  id: string;
  title: string;
  page_type: WikiPageType;
  category: string;
  summary: string;
  visibility: WikiVisibility;
  parent_id: string | null;
  updated_at: string;
}

export interface WikiRef {
  type: "page" | "character" | "hex";
  id: string;
  name: string;
}

export interface WikiPage extends WikiSummary {
  campaign_id: string;
  attributes: Record<string, string>;
  body: string;
  edit_body: string | null;
  dm_notes: string | null;
  edit_dm_notes: string | null;
  hex_ids: string[];
  events: WikiEvent[];
  refs: WikiRef[];
  backlinks: WikiSummary[];
  children: WikiSummary[];
  revision: number;
  author_name: string | null;
  updated_by_name: string | null;
  created_at: string;
  unresolved: string[];
  can_edit: boolean;
  /** "known" pages: who knows (players get only their own characters). */
  known_by: string[];
  known_by_names: string[];
}

export interface WikiRevisionSummary {
  number: number;
  author_name: string | null;
  created_at: string;
  note: string;
  title: string;
}

export interface WikiRevision extends WikiRevisionSummary {
  snapshot: {
    title: string;
    page_type: WikiPageType;
    category: string;
    attributes: Record<string, string>;
    summary: string;
    body: string;
    dm_notes: string;
    visibility: WikiVisibility;
    parent_id: string | null;
    hex_ids: string[];
    events?: { date: string; title: string; text: string; dm_only: boolean }[];
  };
}

export interface StockLine {
  id: string;
  item: Item;
  price: number;
  currency: string;
  stock: number | null;
  buy_back: number;
}

export interface Shop {
  id: string;
  name: string;
  description: string;
  keeper: string;
  hub_id: string | null;
  hub_name: string | null;
  visible: boolean;
  is_open: boolean;
  buys_items: boolean;
  sell_rate: number;
  /** Prices follow the buyer's standing with this faction. */
  faction_id?: string | null;
  stock: StockLine[];
}

export interface Quote {
  item_id: string;
  price: number;
  currency: string;
}

export interface TradeBundle {
  items: { item: Item; quantity: number }[];
  currencies: Record<string, number>;
}

export interface Trade {
  id: string;
  created_at: string;
  status: "pending" | "accepted" | "declined" | "cancelled";
  message: string;
  from_character_id: string;
  from_character_name: string;
  from_owner_name: string | null;
  to_character_id: string;
  to_character_name: string;
  to_owner_name: string | null;
  give: TradeBundle;
  get: TradeBundle;
  decided_at: string | null;
  txn_id: string | null;
  reversed: boolean;
  can_accept: boolean;
  can_cancel: boolean;
}

export interface CatchupChronicle {
  id: string;
  kind: "recollection" | "official";
  title: string;
  excerpt: string;
  author_name: string | null;
  session_date: string | null;
  adventure_id: string | null;
  at: string;
}

export interface CatchupSession {
  id: string;
  title: string;
  summary: string;
  dm_name: string | null;
  starts_at: string | null;
  completed_at: string | null;
  party: { character_id: string; name: string; player_name: string | null }[];
  recap_ids: string[];
  world_date?: string | null;
}

export interface CatchupHex {
  id: string;
  map_id: string;
  map_name: string;
  q: number;
  r: number;
  label: string;
  revealed_at: string | null;
}

export interface RewardLine {
  character_id: string;
  character_name: string;
  currency: string;
  amount: number;
}

export interface Digest {
  since: string;
  until: string;
  scope: "campaign" | "character" | "region";
  scope_label: string;
  sessions: CatchupSession[];
  chronicle: CatchupChronicle[];
  hexes: CatchupHex[];
  hexes_total: number;
  wiki: { id: string; title: string; page_type: WikiPageType; summary: string; is_new: boolean; at: string }[];
  adventures: { id: string; title: string; starts_at: string | null; published_at: string | null }[];
  rewards: RewardLine[];
  empty: boolean;
}

export interface SessionSummary extends CatchupSession {
  recaps: CatchupChronicle[];
  rewards: RewardLine[];
  hexes_revealed: CatchupHex[];
  start_hex: CatchupHex | null;
  world: Outcome[];
}

export interface Timeline {
  days: { day: string; sessions: CatchupSession[]; chronicle: CatchupChronicle[] }[];
  next_before: string | null;
}

export interface CalendarLinks {
  url: string;
  campaign_urls: Record<string, string>;
}

export interface AdventureSeries {
  id: string;
  campaign_id: string;
  dm_id: string | null;
  title: string;
  latest_adventure_id: string | null;
  every_weeks: number;
  /** 0 = Monday */
  weekday: number;
  time_local: string;
  timezone: string;
  post_days_before: number;
  until: string | null;
  max_occurrences: number | null;
  created_count: number;
  skip_dates: string[];
  paused: boolean;
  ended: boolean;
  /** Local start times still to come, e.g. 2026-12-24T19:30. */
  next_local: string[];
  can_manage: boolean;
}

export interface TimePollOption {
  index: number;
  at: string;
  at_local: string;
  votes: number;
  voters: string[];
  /** Members whose usual availability covers this hour. */
  usually_free: number;
}

export interface TimePoll {
  id: string;
  campaign_id: string;
  adventure_id: string;
  title: string;
  note: string;
  timezone: string;
  options: TimePollOption[];
  closes_at: string | null;
  voting_open: boolean;
  status: "open" | "closed" | "cancelled";
  chosen: number | null;
  respondents: number;
  my_choices: number[] | null;
  can_manage: boolean;
}

export interface TableSafety {
  lines: string[];
  veils: string[];
  tools: string;
  content_notes: string[];
}

export interface MyLimits {
  lines: string[];
  veils: string[];
  note: string;
}

export interface PartySafety {
  members: { user_id: string; name: string; lines: string[]; veils: string[]; note: string }[];
  conflicts: string[];
}

export interface SafetyReport {
  id: string;
  created_at: string;
  adventure_id: string | null;
  adventure_title: string | null;
  author_name: string | null;
  mine: boolean;
  text: string;
  status: "open" | "resolved";
  response: string;
  resolved_at: string | null;
}

export interface WorldCalendar {
  configured: boolean;
  months: { name: string; days: number }[];
  weekdays: string[];
  era: string;
  first_weekday: number;
  pace: "real" | "manual";
  today_day: number | null;
  today: { year: number; month: number; month_name: string; day: number; weekday: string } | null;
  today_label: string | null;
  presets: Record<string, { months: { name: string; days: number }[]; weekdays: string[]; era: string }>;
  can_edit: boolean;
  can_advance: boolean;
}

export interface FactionRank {
  name: string;
  min: number;
  price_percent: number;
}

export interface Faction {
  id: string;
  name: string;
  summary: string;
  wiki_page_id: string | null;
  visible: boolean;
  ranks: FactionRank[];
  standings: { character_id: string; character_name: string; owner_name: string | null; score: number; rank: string }[];
}

export interface CharacterReputation {
  standings: { faction_id: string; faction_name: string; visible: boolean; score: number; rank: string; price_percent: number }[];
  history: { id: string; created_at: string; faction_id: string; faction_name: string; amount: number; reason: string; adventure_id: string | null; author_name: string | null }[];
}

export interface DowntimeItemLine {
  item_id: string;
  name: string;
  quantity: number;
}

export interface DowntimeActivity {
  id: string;
  name: string;
  description: string;
  kind: "activity" | "craft";
  costs: Record<string, number>;
  inputs: DowntimeItemLine[];
  outputs: DowntimeItemLine[];
  rewards: Record<string, number>;
  needs_approval: boolean;
  active: boolean;
  tradesman_id: string | null;
  tradesman_name: string | null;
  trade: string | null;
  hub_id: string | null;
  hub_name: string | null;
  cooldown_days: number;
}

export interface Tradesman {
  id: string;
  hub_id: string;
  hub_name: string;
  name: string;
  trade: string;
  description: string;
  wiki_page_id: string | null;
  active: boolean;
}

export interface TradesmanPreset {
  key: string;
  trade: string;
  description: string;
  activities: string[];
}

export interface DowntimeRequest {
  id: string;
  created_at: string;
  activity_id: string | null;
  activity_name: string;
  character_id: string;
  character_name: string;
  player_name: string | null;
  times: number;
  note: string;
  status: "pending" | "done" | "rejected" | "withdrawn";
  result: string;
  decided_at: string | null;
  txn_summary: string | null;
  can_decide: boolean;
  can_withdraw: boolean;
}

export type RandomTableKind = "encounter" | "weather" | "rumour" | "other";

export interface RandomTableEntry {
  text: string;
  weight: number;
}

export interface RandomTable {
  id: string;
  name: string;
  kind: RandomTableKind;
  description: string;
  chance: number;
  entries: RandomTableEntry[];
  terrains: string[];
  hub_id: string | null;
  hub_name: string | null;
  hub_radius: number;
}

export interface RandomRoll {
  id: string;
  created_at: string;
  table_id: string | null;
  table_name: string;
  kind: RandomTableKind;
  result: string;
  map_id: string | null;
  q: number | null;
  r: number | null;
  hex_label: string | null;
  rolled_by: string | null;
  lead_id: string | null;
}

export interface Handout {
  id: string;
  created_at: string;
  title: string;
  body: string;
  image_id: string | null;
  adventure_id: string | null;
  adventure_title: string | null;
  audience: "party" | "characters" | "everyone";
  character_ids: string[];
  character_names: string[];
  released_at: string | null;
  can_edit: boolean;
}

export interface WikiTemplate {
  id: string;
  name: string;
  page_type: WikiPageType;
  category: string;
  attributes: Record<string, string>;
  summary: string;
  body: string;
  dm_notes: string;
  builtin: boolean;
}
