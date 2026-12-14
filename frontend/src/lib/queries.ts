import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type {
  AttributeDef,
  AuditEntry,
  Campaign,
  Character,
  JournalEntry,
  MapSummary,
  MapView,
  Member,
  Ruleset,
  Tile,
  User,
} from "./types";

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
export function useAction<TArgs, TResult = unknown>(fn: (a: TArgs) => Promise<TResult>, invalidate: unknown[][]) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k })),
  });
}

export const useCharacters = (cid: string, f: { status?: string; mine?: boolean; q?: string } = {}, enabled = true) =>
  useQuery({
    queryKey: ["characters", cid, f],
    queryFn: () => api.get<Character[]>(`/campaigns/${cid}/characters?${qs(f)}`),
    enabled,
  });

export const useCharacter = (id: string) =>
  useQuery({ queryKey: ["characters", "one", id], queryFn: () => api.get<Character>(`/characters/${id}`) });

export const useAttributeDefs = (cid: string) =>
  useQuery({
    queryKey: ["attribute-defs", cid],
    queryFn: () => api.get<AttributeDef[]>(`/campaigns/${cid}/character-attributes`),
  });

export const useRulesets = () =>
  useQuery({ queryKey: ["rulesets"], queryFn: () => api.get<Ruleset[]>("/rulesets"), staleTime: Infinity });
