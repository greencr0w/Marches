import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useHubs } from "../lib/queries";
import type { RandomRoll, RandomTable, RandomTableEntry, RandomTableKind } from "../lib/types";
import { ErrorText } from "./ui";

export const KIND_LABEL: Record<RandomTableKind, string> = { encounter: "Encounters", weather: "Weather", rumour: "Rumours", other: "Other" };

export const useRandomTables = (cid: string) =>
  useQuery({ queryKey: ["random-tables", cid], queryFn: () => api.get<RandomTable[]>(`/campaigns/${cid}/random-tables`) });

export const useRandomRolls = (cid: string) =>
  useQuery({ queryKey: ["random-tables", "rolls", cid], queryFn: () => api.get<RandomRoll[]>(`/campaigns/${cid}/random-rolls`) });

/** One entry per line. "3: Wolves" gives it a weight of 3 (three times as likely as a weight of 1). */
export function parseEntries(text: string): RandomTableEntry[] {
  return text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const m = l.match(/^(\d{1,4})\s*[:|]\s*(.+)$/);
      return m ? { weight: +m[1], text: m[2].trim() } : { weight: 1, text: l };
    });
}

export const entriesText = (es: RandomTableEntry[]) => es.map((e) => (e.weight === 1 ? e.text : `${e.weight}: ${e.text}`)).join("\n");

/** Turn a rolled rumour into a secret rumour lead (optionally at a hub). */
export function MakeRumour({ cid, roll }: { cid: string; roll: RandomRoll }) {
  const hubs = useHubs(cid).data ?? [];
  const [hub, setHub] = useState("");
  const make = useAction(() => api.post(`/random-rolls/${roll.id}/rumour`, { hub_id: hub || null }), [["random-tables"], ["hubs"]]);
  if (roll.lead_id || make.isSuccess) return <span className="text-xs text-moss-700">Added as a secret rumour</span>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1 text-xs">
      <select className="input py-0.5 text-xs" aria-label="Hub for the rumour" value={hub} onChange={(e) => setHub(e.target.value)}>
        <option value="">No hub</option>
        {hubs.map((h) => (
          <option key={h.id} value={h.id}>
            {h.name}
          </option>
        ))}
      </select>
      <button className="btn px-2 py-0.5 text-xs" disabled={make.isPending} onClick={() => make.mutate(undefined)}>
        Add as a rumour
      </button>
      <ErrorText error={make.error} />
    </span>
  );
}

export function RollResult({ cid, x }: { cid: string; x: RandomRoll }) {
  return (
    <div>
      <span className="text-xs text-ink-500">{x.table_name}: </span>
      {x.result ? <span>{x.result}</span> : <span className="text-ink-500 italic">nothing happens</span>}
      {x.kind === "rumour" && x.result && (
        <div className="mt-1">
          <MakeRumour cid={cid} roll={x} />
        </div>
      )}
    </div>
  );
}

/** DMs on the map: roll the tables that fit this hex's terrain and nearby hubs. */
export function HexRoll({ cid, mapId, q, r }: { cid: string; mapId: string; q: number; r: number }) {
  const [kinds, setKinds] = useState<RandomTableKind[]>(["encounter", "weather"]);
  const roll = useAction(
    () => api.post<RandomRoll[]>(`/campaigns/${cid}/random-tables/roll-hex`, { map_id: mapId, q, r, kinds }),
    [["random-tables", "rolls", cid]],
  );
  return (
    <div className="space-y-1 rounded border border-ink-700/20 p-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold text-ink-500 uppercase">Random tables</span>
        {(["encounter", "weather", "rumour"] as RandomTableKind[]).map((k) => (
          <label key={k} className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={kinds.includes(k)} onChange={(e) => setKinds(e.target.checked ? [...kinds, k] : kinds.filter((x) => x !== k))} />
            {KIND_LABEL[k]}
          </label>
        ))}
      </div>
      <button className="btn px-2 py-0.5 text-xs" disabled={roll.isPending || kinds.length === 0} onClick={() => roll.mutate(undefined)}>
        Roll for this hex
      </button>
      {roll.data && roll.data.length === 0 && <p className="text-xs text-ink-500">No tables fit this hex.</p>}
      {roll.data?.map((x) => <RollResult key={x.id} cid={cid} x={x} />)}
      <ErrorText error={roll.error} />
    </div>
  );
}
