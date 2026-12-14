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
