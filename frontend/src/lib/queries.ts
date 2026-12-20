import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api } from "./api";
import type { Adventure, AdventureFieldDef, AttributeDef, AuditEntry, AvailabilityView, BalanceRow, Campaign, Character, Currency, Digest, Hub, HubPage, Inventory, Item, JournalEntry, Lead, Ledger, LedgerEntry, LootTable, MapSummary, MapView, MarkerPlace, Member, Notification, Outcome, Quote, Ruleset, SessionSummary, SheetProvider, Shop, Sketch, Tile, Timeline, Trade, Txn, User, WikiPage, WikiRevision, WikiRevisionSummary, WikiSummary } from "./types";

const qs = (o: Record<string, string | boolean | undefined>) =>
  new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined && v !== "" && v !== false).map(([k, v]) => [k, String(v)]));

export const useMe = () =>
  useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<User>("/auth/me").catch((e) => (e.status === 401 ? null : Promise.reject(e))),
    staleTime: 60_000,
  });

export const useAuthConfig = () =>
  useQuery({
    queryKey: ["auth-config"],
    queryFn: () => api.get<{ discord_enabled: boolean; dev_login: boolean; password_login: boolean }>("/auth/config"),
  });

export const useCampaigns = () => useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<Campaign[]>("/campaigns") });

export const useCampaign = (cid: string) =>
  useQuery({ queryKey: ["campaign", cid], queryFn: () => api.get<Campaign>(`/campaigns/${cid}`) });

export const useMembers = (cid: string) =>
  useQuery({ queryKey: ["members", cid], queryFn: () => api.get<Member[]>(`/campaigns/${cid}/members`) });

export const useAudit = (cid: string, enabled: boolean) =>
  useQuery({
    queryKey: ["audit", cid],
    queryFn: () => api.get<AuditEntry[]>(`/campaigns/${cid}/audit?limit=50`),
    enabled,
  });

export const useMaps = (cid: string) =>
  useQuery({ queryKey: ["maps", cid], queryFn: () => api.get<MapSummary[]>(`/campaigns/${cid}/maps`) });

export const useMapView = (mapId: string | undefined, asPlayer: boolean) =>
  useQuery({
    queryKey: ["map", mapId, asPlayer],
    queryFn: () => api.get<MapView>(`/maps/${mapId}${asPlayer ? "?as_player=true" : ""}`),
    enabled: !!mapId,
  });

/** Player cartography on a map. Lives under the map's query key so live map updates refresh it. */
export const useSketches = (mapId: string | undefined, asPlayer: boolean) =>
  useQuery({
    queryKey: ["map", mapId, "sketches", asPlayer],
    queryFn: () => api.get<Sketch[]>(`/maps/${mapId}/sketches${asPlayer ? "?as_player=true" : ""}`),
    enabled: !!mapId,
  });

export const useTiles = (cid: string) =>
  useQuery({ queryKey: ["tiles", cid], queryFn: () => api.get<Tile[]>(`/campaigns/${cid}/tiles`) });

export interface JournalFilter {
  kind?: string;
  status?: string;
  hex_id?: string;
  q?: string;
}

export const useJournal = (cid: string, f: JournalFilter = {}, enabled = true) =>
  useQuery({
    queryKey: ["journal", cid, f],
    queryFn: () => {
      const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v) as [string, string][]);
      return api.get<JournalEntry[]>(`/campaigns/${cid}/journal?${p}`);
    },
    enabled,
  });

/** A mutation that refreshes the given query keys on success. */
/**
 * A write to the API. Calls made while the previous one is still running are dropped, so a double
 * click (or a click plus Enter) can't save twice. Pass { concurrent: true } where overlapping calls
 * are intended, such as painting several hexes quickly.
 */
export function useAction<TArgs, TResult = unknown>(
  fn: (a: TArgs) => Promise<TResult>,
  invalidate: unknown[][],
  opts: { concurrent?: boolean } = {},
) {
  const qc = useQueryClient();
  const busy = useRef(false);
  const m = useMutation({
    mutationFn: fn,
    onSuccess: () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k })),
    onSettled: () => {
      busy.current = false;
    },
  });
  const mutate = ((...args: Parameters<typeof m.mutate>) => {
    if (busy.current && !opts.concurrent) return;
    busy.current = true;
    m.mutate(...args);
  }) as typeof m.mutate;
  return { ...m, mutate };
}

export const useCharacters = (cid: string, f: { status?: string; mine?: boolean; q?: string } = {}, enabled = true) =>
  useQuery({
    queryKey: ["characters", cid, f],
    queryFn: () => api.get<Character[]>(`/campaigns/${cid}/characters?${qs(f)}`),
    enabled,
  });

export const useCharacter = (id: string) =>
  useQuery({ queryKey: ["characters", "one", id], queryFn: () => api.get<Character>(`/characters/${id}`) });

export const useAdventureFields = (cid: string) =>
  useQuery({
    queryKey: ["adventure-fields", cid],
    queryFn: () => api.get<AdventureFieldDef[]>(`/campaigns/${cid}/adventure-fields`),
  });

export const useAttributeDefs = (cid: string) =>
  useQuery({
    queryKey: ["attribute-defs", cid],
    queryFn: () => api.get<AttributeDef[]>(`/campaigns/${cid}/character-attributes`),
  });

export const useRulesets = () =>
  useQuery({ queryKey: ["rulesets"], queryFn: () => api.get<Ruleset[]>("/rulesets"), staleTime: Infinity });

export const useSheetProviders = () =>
  useQuery({ queryKey: ["sheet-providers"], queryFn: () => api.get<SheetProvider[]>("/sheet-providers"), staleTime: 60_000 });

export interface AdventureFilter {
  when?: "upcoming" | "past" | "all";
  /** Typed field filters, e.g. ["danger:<=3", "region:North"]. */
  attr?: string[];
  level?: string;
  tag?: string;
  dm_id?: string;
  q?: string;
  hub_id?: string;
  avoid_my_lines?: boolean;
}

export const useAdventures = (cid: string, f: AdventureFilter = {}) =>
  useQuery({
    queryKey: ["adventures", cid, f],
    queryFn: () => {
      const { attr = [], ...rest } = f;
      const p = qs({ ...rest });
      attr.forEach((a) => p.append("attr", a));
      return api.get<Adventure[]>(`/campaigns/${cid}/adventures?${p}`);
    },
  });

export const useAdventure = (id: string) =>
  useQuery({ queryKey: ["adventures", "one", id], queryFn: () => api.get<Adventure>(`/adventures/${id}`) });

export const useAvailability = (cid: string) =>
  useQuery({ queryKey: ["availability", cid], queryFn: () => api.get<AvailabilityView>(`/campaigns/${cid}/availability`) });

export const useNotifications = () =>
  useQuery({ queryKey: ["notifications"], queryFn: () => api.get<Notification[]>("/notifications"), refetchInterval: 120_000 });

export const useCurrencies = (cid: string) =>
  useQuery({ queryKey: ["currencies", cid], queryFn: () => api.get<Currency[]>(`/campaigns/${cid}/currencies`) });

// Under "characters" so the live characters.updated event refreshes them too.
export const useLedger = (charId: string, enabled = true) =>
  useQuery({ queryKey: ["characters", "ledger", charId], queryFn: () => api.get<Ledger>(`/characters/${charId}/ledger`), enabled });

export const useBalances = (cid: string, enabled = true) =>
  useQuery({ queryKey: ["characters", "balances", cid], queryFn: () => api.get<BalanceRow[]>(`/campaigns/${cid}/balances`), enabled });

export const useAdventureRewards = (advId: string, enabled = true) =>
  useQuery({ queryKey: ["characters", "rewards", advId], queryFn: () => api.get<LedgerEntry[]>(`/adventures/${advId}/rewards`), enabled });

export const useHubs = (cid: string) =>
  useQuery({ queryKey: ["hubs", cid], queryFn: () => api.get<Hub[]>(`/campaigns/${cid}/hubs`) });

export const useLeads = (cid: string, f: { hub_id?: string; kind?: string } = {}) =>
  useQuery({ queryKey: ["hubs", "leads", cid, f], queryFn: () => api.get<Lead[]>(`/campaigns/${cid}/leads?${qs(f)}`) });

export const useItems = (cid: string, archived = false) =>
  useQuery({ queryKey: ["items", cid, archived], queryFn: () => api.get<Item[]>(`/campaigns/${cid}/items?${qs({ archived })}`) });

// A 404 means the owner hid it from other players: don't retry.
export const useInventory = (charId: string, enabled = true) =>
  useQuery({ queryKey: ["characters", "inventory", charId], queryFn: () => api.get<Inventory>(`/characters/${charId}/inventory`), enabled, retry: false });

export const useLootTables = (cid: string) =>
  useQuery({ queryKey: ["loot-tables", cid], queryFn: () => api.get<LootTable[]>(`/campaigns/${cid}/loot-tables`) });

export const useEconomyActivity = (cid: string, enabled = true) =>
  useQuery({ queryKey: ["characters", "activity", cid], queryFn: () => api.get<Txn[]>(`/campaigns/${cid}/economy/activity`), enabled });

function uuid4(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID(); // needs https or localhost
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/**
 * An id for one economy action, sent as request_id. Resending it (a retry after a dropped connection,
 * a second tab) gets the first answer back instead of buying twice. Call renew() after a success.
 */
export function useRequestId(): [string, () => void] {
  const [id, setId] = useState(uuid4);
  return [id, () => setId(uuid4())];
}

export interface WikiFilter {
  q?: string;
  page_type?: string;
  category?: string;
  links_to?: string;
}

// Everything wiki lives under ["wiki", cid] so the live wiki.updated event refreshes it all.
export const useWikiPages = (cid: string, f: WikiFilter = {}, enabled = true) =>
  useQuery({
    queryKey: ["wiki", cid, "list", f],
    queryFn: () => api.get<WikiSummary[]>(`/campaigns/${cid}/wiki?${qs({ ...f })}`),
    enabled,
  });

/** Map markers that link to a wiki page (only those the viewer could see on the map). */
export const useMarkersLinkingTo = (cid: string, pageId: string | undefined) =>
  useQuery({
    queryKey: ["map", "links-to-page", cid, pageId],
    queryFn: () => api.get<MarkerPlace[]>(`/campaigns/${cid}/markers?page=${pageId}`),
    enabled: !!pageId,
  });

export const useWikiPage = (cid: string, id: string | undefined) =>
  useQuery({ queryKey: ["wiki", cid, "page", id], queryFn: () => api.get<WikiPage>(`/wiki/${id}`), enabled: !!id });

export const useWikiCategories = (cid: string) =>
  useQuery({ queryKey: ["wiki", cid, "categories"], queryFn: () => api.get<string[]>(`/campaigns/${cid}/wiki/categories`) });

export const useWikiRevisions = (cid: string, id: string, enabled = true) =>
  useQuery({
    queryKey: ["wiki", cid, "revisions", id],
    queryFn: () => api.get<WikiRevisionSummary[]>(`/wiki/${id}/revisions`),
    enabled,
  });

export const useWikiRevision = (cid: string, id: string, n: number | undefined) =>
  useQuery({
    queryKey: ["wiki", cid, "revision", id, n],
    queryFn: () => api.get<WikiRevision>(`/wiki/${id}/revisions/${n}`),
    enabled: n !== undefined,
    staleTime: Infinity,
  });

export const useShops = (cid: string) => useQuery({ queryKey: ["shops", cid], queryFn: () => api.get<Shop[]>(`/campaigns/${cid}/shops`) });

// Under "characters" so a purchase or sale anywhere refreshes the offer.
export const useQuotes = (shopId: string, charId: string) =>
  useQuery({
    queryKey: ["characters", "quotes", shopId, charId],
    queryFn: () => api.get<Quote[]>(`/shops/${shopId}/quotes?character_id=${charId}`),
    enabled: !!charId,
  });

export const useTrades = (cid: string) => useQuery({ queryKey: ["trades", cid], queryFn: () => api.get<Trade[]>(`/campaigns/${cid}/trades`) });

export interface CatchupScope {
  character?: string;
  hex?: string;
  radius?: string;
  since?: string;
}

// Under ["catchup", cid] so wiki, journal, map and adventure events can refresh it.
export const useDigest = (cid: string, s: CatchupScope = {}) =>
  useQuery({
    queryKey: ["catchup", cid, "digest", s],
    queryFn: () =>
      s.character
        ? api.get<Digest>(`/characters/${s.character}/catchup?${qs({ since: s.since })}`)
        : api.get<Digest>(`/campaigns/${cid}/catchup?${qs({ hex_id: s.hex, radius: s.radius, since: s.since })}`),
  });

export const useTimeline = (cid: string, before?: string) =>
  useQuery({
    queryKey: ["catchup", cid, "timeline", before],
    queryFn: () => api.get<Timeline>(`/campaigns/${cid}/timeline?${qs({ before })}`),
  });

export const useSessionSummary = (cid: string, advId: string) =>
  useQuery({
    queryKey: ["catchup", cid, "summary", advId],
    queryFn: () => api.get<SessionSummary>(`/adventures/${advId}/summary`),
  });

export const useWikiGraph = (cid: string) =>
  useQuery({
    queryKey: ["wiki", cid, "graph"],
    queryFn: () => api.get<{ nodes: WikiSummary[]; edges: [string, string][] }>(`/campaigns/${cid}/wiki/graph`),
  });

export const useHubPages = (cid: string, hubId: string) =>
  useQuery({ queryKey: ["hubs", "pages", cid, hubId], queryFn: () => api.get<HubPage[]>(`/hubs/${hubId}/pages`) });

export const useOutcomes = (advId: string) =>
  useQuery({ queryKey: ["adventures", "outcomes", advId], queryFn: () => api.get<Outcome[]>(`/adventures/${advId}/outcomes`) });
