export type Role = "player" | "dm" | "admin";
export type Visibility = "unknown" | "revealed" | "dm_only";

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
  orientation: "pointy" | "flat";
  hex_scale_miles: number;
  cols: number;
  rows: number;
  visible_to_players: boolean;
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
  kind: "settlement" | "dungeon" | "landmark" | "poi";
  label: string;
  description: string;
  visibility: Visibility;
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
  dm_notes: string;
  discover_with_hex: boolean;
  can_manage: boolean;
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
  kind: "reward" | "manual" | "correction" | "transfer" | "reset" | "purchase";
  reason: string;
  author_name: string | null;
  adventure_id: string | null;
  adventure_title: string | null;
  corrects_id: string | null;
  corrected: boolean;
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
