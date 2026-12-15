import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction, useHubs, useLeads, useMapView, useMaps, useOutcomes, useWikiPages } from "../lib/queries";
import type { Adventure, Campaign, Outcome } from "../lib/types";
import { ErrorText } from "./ui";

const VERB: Record<Outcome["kind"], string> = {
  hex_revealed: "Explored",
  hub_discovered: "Found the town of",
  lead_known: "Learned of",
  quest_status: "Quest",
  npc_met: "Met",
};

function line(o: Outcome) {
  if (o.kind === "quest_status") return `${o.label}: ${o.detail}`;
  return o.label;
}

/** What the session changed in the world: hexes, hubs, quests and rumours, NPCs met. */
export function WorldChanges({ items, cid, onRemove }: { items: Outcome[]; cid: string; onRemove?: (id: string) => void }) {
  if (items.length === 0) return null;
  return (
    <ul className="space-y-1 text-sm">
      {items.map((o) => (
        <li key={o.id} className="flex flex-wrap items-baseline gap-2">
          <span className="text-ink-500">{VERB[o.kind]}</span>
          {o.kind === "npc_met" ? (
            <Link className="underline" to={`/c/${cid}/wiki/${o.target_id}`}>
              {line(o)}
            </Link>
          ) : o.kind === "hub_discovered" ? (
            <Link className="underline" to={`/c/${cid}/hubs/${o.target_id}`}>
              {line(o)}
            </Link>
          ) : o.kind === "hex_revealed" ? (
            <Link className="underline" to={`/c/${cid}/catchup?hex=${o.target_id}`} title="What happened around here">
              {line(o)}
            </Link>
          ) : (
            <span>{line(o)}</span>
          )}
          {onRemove && (
            <button className="text-xs text-ink-500 underline" onClick={() => onRemove(o.id)} title="Removes the record only; the change stays">
              remove record
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

/** On the adventure page: the session's world changes, and for its DM a form to record more. */
export function SessionWorldPanel({ a, campaign }: { a: Adventure; campaign: Campaign }) {
  const outcomes = useOutcomes(a.id);
  const [open, setOpen] = useState(false);
  const remove = useAction((id: string) => api.del(`/outcomes/${id}`), [["adventures"], ["catchup"]]);
  const items = outcomes.data ?? [];
  if (a.status !== "completed" && !(a.can_manage && a.status === "open")) return null;
  if (!a.can_manage && items.length === 0) return null;
  return (
    <section className="card space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="text-xl font-semibold">What changed in the world</h2>
        <span className="flex-1" />
        {a.can_manage && !open && (
          <button className="btn" onClick={() => setOpen(true)}>
            Record changes
          </button>
        )}
      </div>
      {items.length === 0 && !open && <p className="text-sm text-ink-500">Nothing recorded yet: hexes explored, towns found, quests moved, NPCs met.</p>}
      <WorldChanges items={items} cid={campaign.id} onRemove={a.can_manage ? (id) => remove.mutate(id) : undefined} />
      {open && <RecordForm a={a} campaign={campaign} onDone={() => setOpen(false)} />}
    </section>
  );
}

function Picker({ label, options, value, onChange }: { label: string; options: { id: string; label: string }[]; value: string[]; onChange: (v: string[]) => void }) {
  if (options.length === 0) return null;
  return (
    <fieldset className="space-y-1 text-sm">
      <legend className="text-xs font-semibold text-ink-500 uppercase">{label}</legend>
      <div className="flex max-h-40 flex-wrap gap-x-3 gap-y-1 overflow-auto">
        {options.map((o) => (
          <label key={o.id} className="inline-flex items-center gap-1">
            <input type="checkbox" checked={value.includes(o.id)} onChange={(e) => onChange(e.target.checked ? [...value, o.id] : value.filter((x) => x !== o.id))} />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function RecordForm({ a, campaign, onDone }: { a: Adventure; campaign: Campaign; onDone: () => void }) {
  const mapId = useMaps(campaign.id).data?.[0]?.id;
  const cells = useMapView(mapId, false).data?.cells ?? [];
  const hubs = useHubs(campaign.id).data ?? [];
  const leads = useLeads(campaign.id).data ?? [];
  const npcs = useWikiPages(campaign.id, { page_type: "npc" }).data ?? [];
  const [hexes, setHexes] = useState<string[]>([]);
  const [found, setFound] = useState<string[]>([]);
  const [learned, setLearned] = useState<string[]>([]);
  const [met, setMet] = useState<string[]>([]);
  const [quests, setQuests] = useState<Record<string, string>>({});
  const fogged = cells.filter((x) => x.visibility === "unknown").map((x) => ({ id: x.id, label: x.label || `${x.q},${x.r}` }));
  const save = useAction(
    () =>
      api.post(`/adventures/${a.id}/outcomes`, {
        reveal_hex_ids: hexes,
        discover_hub_ids: found,
        lead_known_ids: learned,
        quest_status: Object.fromEntries(Object.entries(quests).filter(([, v]) => v)),
        npcs_met: met,
      }),
    [["adventures"], ["hubs"], ["map"], ["catchup"]],
  );
  return (
    <div className="space-y-3 border-t border-ink-700/10 pt-3">
      <p className="text-sm text-ink-500">Everything ticked here happens now: hexes are revealed, towns found, rumours and quests made known to players.</p>
      <Picker label="Hexes explored" options={fogged.sort((x, y) => x.label.localeCompare(y.label))} value={hexes} onChange={setHexes} />
      <Picker label="Towns found" options={hubs.filter((h) => !h.discovered).map((h) => ({ id: h.id, label: h.name }))} value={found} onChange={setFound} />
      <Picker label="Rumours and quests learned" options={leads.filter((x) => !x.known).map((x) => ({ id: x.id, label: x.title }))} value={learned} onChange={setLearned} />
      {leads.some((x) => x.kind === "quest") && (
        <fieldset className="space-y-1 text-sm">
          <legend className="text-xs font-semibold text-ink-500 uppercase">Quests moved</legend>
          {leads
            .filter((x) => x.kind === "quest")
            .map((x) => (
              <label key={x.id} className="flex items-center gap-2">
                <span className="w-56 truncate">{x.title}</span>
                <select className="input w-40" value={quests[x.id] ?? ""} onChange={(e) => setQuests({ ...quests, [x.id]: e.target.value })}>
                  <option value="">no change ({x.status})</option>
                  <option value="open">open</option>
                  <option value="completed">completed</option>
                  <option value="failed">failed</option>
                </select>
              </label>
            ))}
        </fieldset>
      )}
      <Picker label="NPCs met" options={npcs.map((p) => ({ id: p.id, label: p.title }))} value={met} onChange={setMet} />
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          Record
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </div>
  );
}
