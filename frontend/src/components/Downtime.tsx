import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useCharacters, useCurrencies, useHubs, useItems } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign, Character, Currency, DowntimeActivity, DowntimeItemLine, DowntimeRequest, Tradesman, TradesmanPreset } from "../lib/types";
import { price } from "./Inventory";
import { Empty, ErrorText } from "./ui";

const useActivities = (cid: string, all: boolean) =>
  useQuery({
    queryKey: ["downtime", "activities", cid, all],
    queryFn: () => api.get<DowntimeActivity[]>(`/campaigns/${cid}/downtime-activities?include_inactive=${all}`),
  });

const useRequests = (cid: string) =>
  useQuery({ queryKey: ["downtime", "requests", cid], queryFn: () => api.get<DowntimeRequest[]>(`/campaigns/${cid}/downtime`) });

const useTradesmen = (cid: string) =>
  useQuery({ queryKey: ["downtime", "tradesmen", cid], queryFn: () => api.get<Tradesman[]>(`/campaigns/${cid}/tradesmen`) });

// Spending changes balances and inventories, which live under "characters".
const INV = [["downtime"], ["characters"]];

const coins = (m: Record<string, number>, curs: Currency[], times = 1) =>
  Object.entries(m)
    .filter(([, v]) => v)
    .map(([k, v]) => price(v * times, k, curs))
    .join(", ");

const things = (xs: DowntimeItemLine[], times = 1) => xs.map((x) => `${x.quantity * times > 1 ? `${x.quantity * times}× ` : ""}${x.name}`).join(", ");

function Recipe({ a, curs, times = 1 }: { a: DowntimeActivity; curs: Currency[]; times?: number }) {
  const cost = [coins(a.costs, curs, times), things(a.inputs, times)].filter(Boolean).join(", ");
  const gain = [things(a.outputs, times), coins(a.rewards, curs, times)].filter(Boolean).join(", ");
  return (
    <p className="text-ink-600">
      <span>Costs: {cost || "nothing"}</span>
      <span className="mx-1">→</span>
      <span>{gain || (a.needs_approval ? "whatever the DM decides" : "nothing")}</span>
    </p>
  );
}

export function Downtime({ c, isDm }: { c: Campaign; isDm: boolean }) {
  const [editing, setEditing] = useState<DowntimeActivity | "new" | null>(null);
  const acts = useActivities(c.id, isDm).data ?? [];
  const reqs = useRequests(c.id).data ?? [];
  const curs = useCurrencies(c.id).data ?? [];
  const pending = reqs.filter((r) => r.can_decide);
  const shown = acts.filter((a) => a.active);
  return (
    <div className="space-y-4">
      <p className="text-sm text-ink-600">
        Between adventures, characters can train, carouse, research or craft. Costs come off their coin and inventory, and what they get goes straight
        on, all in one entry a DM can undo.
      </p>
      {!isDm && <Staying c={c} />}
      {isDm && <TradesmenAdmin c={c} />}
      {isDm && pending.length > 0 && (
        <section className="card space-y-2">
          <h2 className="font-display text-lg">Waiting for you ({pending.length})</h2>
          {pending.map((r) => (
            <Decide key={r.id} c={c} r={r} act={acts.find((a) => a.id === r.activity_id)} curs={curs} />
          ))}
        </section>
      )}
      <section className="space-y-2">
        <div className="flex items-center gap-2">
          <h2 className="font-display text-lg">Things to do</h2>
          {isDm && (
            <button className="btn ml-auto" onClick={() => setEditing("new")}>
              New activity or recipe
            </button>
          )}
        </div>
        {editing && <ActivityEditor c={c} act={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />}
        {shown.length === 0 && !editing && <Empty>{isDm ? "No activities yet. Add training, carousing or a crafting recipe." : "Your DM hasn't added any downtime activities yet."}</Empty>}
        {shown.some((a) => !a.tradesman_id) && (
          <>
            {shown.some((a) => a.tradesman_id) && <h3 className="text-sm font-semibold text-ink-500 uppercase">Anywhere</h3>}
            <div className="grid gap-2 md:grid-cols-2">
              {shown
                .filter((a) => !a.tradesman_id)
                .map((a) => (
                  <ActivityCard key={a.id} c={c} a={a} curs={curs} isDm={isDm} onEdit={() => setEditing(a)} />
                ))}
            </div>
          </>
        )}
        {byHub(shown).map(([hub, people]) => (
          <div key={hub} className="space-y-2">
            <h3 className="text-sm font-semibold text-ink-500 uppercase">In {hub}</h3>
            {people.map(([who, acts]) => (
              <div key={who} className="space-y-1">
                <p className="text-sm">
                  <strong>{who}</strong>
                  {acts[0].trade && <span className="text-ink-500">, {acts[0].trade.toLowerCase()}</span>}
                </p>
                <div className="grid gap-2 md:grid-cols-2">
                  {acts.map((a) => (
                    <ActivityCard key={a.id} c={c} a={a} curs={curs} isDm={isDm} onEdit={() => setEditing(a)} />
                  ))}
                </div>
              </div>
            ))}
          </div>
        ))}
        {isDm && acts.some((a) => !a.active) && (
          <details className="text-sm">
            <summary className="cursor-pointer text-ink-500">Hidden from players ({acts.filter((a) => !a.active).length})</summary>
            <ul className="mt-1 space-y-1">
              {acts
                .filter((a) => !a.active)
                .map((a) => (
                  <li key={a.id}>
                    <button className="underline" onClick={() => setEditing(a)}>
                      {a.name}
                    </button>
                  </li>
                ))}
            </ul>
          </details>
        )}
      </section>
      <section className="card space-y-2 text-sm">
        <h2 className="font-display text-lg">{isDm ? "All requests" : "Your requests"}</h2>
        {reqs.length === 0 && <Empty>Nothing yet.</Empty>}
        {reqs.map((r) => (
          <RequestRow key={r.id} r={r} isDm={isDm} />
        ))}
      </section>
    </div>
  );
}

function ActivityCard({ c, a, curs, isDm, onEdit }: { c: Campaign; a: DowntimeActivity; curs: Currency[]; isDm: boolean; onEdit: () => void }) {
  const chars = (useCharacters(c.id, { mine: !isDm, status: "active" }).data ?? []).filter((x) => !x.is_placeholder);
  const [open, setOpen] = useState(false);
  const [charId, setCharId] = useState("");
  const [times, setTimes] = useState(1);
  const [note, setNote] = useState("");
  const here = (x: Character) => !a.hub_id || x.location_hub_id === a.hub_id;
  const ch = charId || chars.find(here)?.id || chars[0]?.id || "";
  const chosen = chars.find((x) => x.id === ch);
  const away = !!chosen && !here(chosen);
  const go = useAction(() => api.post<DowntimeRequest>(`/campaigns/${c.id}/downtime`, { activity_id: a.id, character_id: ch, times, note }), INV);
  return (
    <div className="card space-y-1 text-sm">
      <div className="flex items-baseline gap-2">
        <h3 className="font-display text-base">{a.name}</h3>
        <span className="rounded bg-parchment-200 px-1.5 text-xs text-ink-600">{a.kind === "craft" ? "Recipe" : "Activity"}</span>
        {!a.needs_approval && <span className="text-xs text-ink-500">no DM needed</span>}
        {a.cooldown_days > 0 && <span className="text-xs text-ink-500">once every {a.cooldown_days} days</span>}
        {isDm && (
          <button className="ml-auto text-xs underline" onClick={onEdit}>
            Edit
          </button>
        )}
      </div>
      {a.description && <p className="whitespace-pre-line">{a.description}</p>}
      <Recipe a={a} curs={curs} />
      {!open ? (
        <button className="btn" disabled={chars.length === 0} onClick={() => setOpen(true)} title={chars.length === 0 ? "You need an active character" : undefined}>
          Do this
        </button>
      ) : (
        <div className="space-y-2 border-t border-parchment-300 pt-2">
          <div className="flex flex-wrap items-center gap-2">
            <select className="input" aria-label="Character" value={ch} onChange={(e) => setCharId(e.target.value)}>
              {chars.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                  {isDm && x.owner_name ? ` (${x.owner_name})` : ""}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1">
              Times <input className="input w-16" type="number" min={1} max={50} value={times} onChange={(e) => setTimes(Math.max(1, +e.target.value))} />
            </label>
          </div>
          {times > 1 && <Recipe a={a} curs={curs} times={times} />}
          {away && (
            <p className="text-xs text-blood-600">
              {chosen!.name} is staying {chosen!.location_hub_name ? `in ${chosen!.location_hub_name}` : "nowhere yet"}, not {a.hub_name}.
              {!isDm && " Change where they're staying above."}
            </p>
          )}
          <textarea className="input w-full" rows={2} placeholder={a.needs_approval ? "Anything the DM should know (optional)" : "Note (optional)"} value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <button
              className="btn btn-primary"
              disabled={!ch || go.isPending || (away && !isDm)}
              onClick={() =>
                go.mutate(undefined, {
                  onSuccess: () => {
                    setOpen(false);
                    setNote("");
                    setTimes(1);
                  },
                })
              }
            >
              {a.needs_approval ? "Ask the DM" : "Do it now"}
            </button>
            <button className="btn" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
          <ErrorText error={go.error} />
        </div>
      )}
      {go.isSuccess && !open && <p className="text-xs text-moss-700">{go.data?.status === "done" ? "Done. It's on your character." : "Sent to the DM."}</p>}
    </div>
  );
}

function Decide({ c, r, act, curs }: { c: Campaign; r: DowntimeRequest; act?: DowntimeActivity; curs: Currency[] }) {
  const items = useItems(c.id).data ?? [];
  const [result, setResult] = useState("");
  const [extraCoins, setExtraCoins] = useState<Record<string, number>>({});
  const [extraItems, setExtraItems] = useState<{ item_id: string; quantity: number }[]>([]);
  const decide = useAction(
    (decision: "approve" | "reject") =>
      api.post(`/downtime/${r.id}/decide`, {
        decision,
        result,
        extra_coins: Object.fromEntries(Object.entries(extraCoins).filter(([, v]) => v > 0)),
        extra_items: extraItems.filter((x) => x.quantity > 0),
      }),
    INV,
  );
  const coinCurs = curs.filter((x) => x.key !== "lvl");
  return (
    <div className="space-y-2 rounded border border-parchment-300 p-2 text-sm">
      <p>
        <strong>{r.character_name}</strong>
        {r.player_name && <span className="text-ink-500"> ({r.player_name})</span>} wants to do <strong>{r.activity_name}</strong>
        {r.times > 1 && ` ×${r.times}`} · <span className="text-ink-500">{fmtDateTime(r.created_at)}</span>
      </p>
      {r.note && <p className="whitespace-pre-line italic">“{r.note}”</p>}
      {act && <Recipe a={act} curs={curs} times={r.times} />}
      <textarea className="input w-full" rows={2} placeholder="What happened (the player sees this)" value={result} onChange={(e) => setResult(e.target.value)} />
      <details>
        <summary className="cursor-pointer text-ink-500">Give something extra</summary>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {coinCurs.map((x) => (
            <label key={x.key} className="flex items-center gap-1">
              {x.name}
              <input
                className="input w-20"
                type="number"
                min={0}
                value={extraCoins[x.key] ?? 0}
                onChange={(e) => setExtraCoins({ ...extraCoins, [x.key]: Math.max(0, +e.target.value) })}
              />
            </label>
          ))}
        </div>
        <ItemLines lines={extraItems} items={items} onChange={setExtraItems} label="Extra item" />
      </details>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={decide.isPending} onClick={() => decide.mutate("approve")}>
          Approve
        </button>
        <button className="btn text-blood-600" disabled={decide.isPending} onClick={() => decide.mutate("reject")}>
          Turn down
        </button>
      </div>
      <ErrorText error={decide.error} />
    </div>
  );
}

const STATUS: Record<DowntimeRequest["status"], string> = { pending: "Waiting for the DM", done: "Done", rejected: "Turned down", withdrawn: "Withdrawn" };

function RequestRow({ r, isDm }: { r: DowntimeRequest; isDm: boolean }) {
  const withdraw = useAction(() => api.del(`/downtime/${r.id}`), INV);
  return (
    <div className="border-t border-parchment-200 pt-2 first:border-0 first:pt-0">
      <div className="flex flex-wrap items-baseline gap-2">
        <strong>{r.activity_name}</strong>
        {r.times > 1 && <span>×{r.times}</span>}
        <span className="text-ink-600">
          {r.character_name}
          {isDm && r.player_name ? ` (${r.player_name})` : ""}
        </span>
        <span className={`text-xs ${r.status === "done" ? "text-moss-700" : r.status === "rejected" ? "text-blood-600" : "text-ink-500"}`}>{STATUS[r.status]}</span>
        <span className="ml-auto text-xs text-ink-500">{fmtDateTime(r.decided_at ?? r.created_at)}</span>
        {r.can_withdraw && (
          <button className="text-xs underline" disabled={withdraw.isPending} onClick={() => withdraw.mutate(undefined)}>
            Withdraw
          </button>
        )}
      </div>
      {r.result && <p className="whitespace-pre-line">{r.result}</p>}
      {r.txn_summary && <p className="text-xs text-ink-500">{r.txn_summary}</p>}
      <ErrorText error={withdraw.error} />
    </div>
  );
}

function ItemLines({
  lines,
  items,
  onChange,
  label,
}: {
  lines: { item_id: string; quantity: number }[];
  items: { id: string; name: string }[];
  onChange: (l: { item_id: string; quantity: number }[]) => void;
  label: string;
}) {
  return (
    <div className="mt-1 space-y-1">
      {lines.map((l, n) => {
        const name = items.find((i) => i.id === l.item_id)?.name ?? "?";
        return (
          <div key={n} className="flex items-center gap-2">
            <input
              className="input w-16"
              type="number"
              min={1}
              aria-label={`How many ${name}`}
              value={l.quantity}
              onChange={(e) => onChange(lines.map((x, i) => (i === n ? { ...x, quantity: Math.max(1, +e.target.value) } : x)))}
            />
            <span>{name}</span>
            <button className="text-blood-600" aria-label={`Remove ${name}`} onClick={() => onChange(lines.filter((_, i) => i !== n))}>
              ✕
            </button>
          </div>
        );
      })}
      <select className="input w-64" value="" aria-label={label} onChange={(e) => e.target.value && onChange([...lines, { item_id: e.target.value, quantity: 1 }])}>
        <option value="">{label}…</option>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.name}
          </option>
        ))}
      </select>
    </div>
  );
}

function CoinInputs({ value, curs, onChange, label }: { value: Record<string, number>; curs: Currency[]; onChange: (v: Record<string, number>) => void; label: string }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="w-20 text-ink-500">{label}</span>
      {curs.map((x) => (
        <label key={x.key} className="flex items-center gap-1">
          {x.name}
          <input
            className="input w-20"
            type="number"
            min={0}
            aria-label={`${label}: ${x.name}`}
            value={value[x.key] ?? 0}
            onChange={(e) => onChange({ ...value, [x.key]: Math.max(0, +e.target.value) })}
          />
        </label>
      ))}
    </div>
  );
}

function ActivityEditor({ c, act, onDone }: { c: Campaign; act?: DowntimeActivity; onDone: () => void }) {
  const items = useItems(c.id).data ?? [];
  const curs = (useCurrencies(c.id).data ?? []).filter((x) => x.key !== "lvl");
  const [name, setName] = useState(act?.name ?? "");
  const [description, setDescription] = useState(act?.description ?? "");
  const [kind, setKind] = useState<DowntimeActivity["kind"]>(act?.kind ?? "activity");
  const [costs, setCosts] = useState<Record<string, number>>(act?.costs ?? {});
  const [rewards, setRewards] = useState<Record<string, number>>(act?.rewards ?? {});
  const strip = (xs: DowntimeItemLine[] = []) => xs.map(({ item_id, quantity }) => ({ item_id, quantity }));
  const [inputs, setInputs] = useState(strip(act?.inputs));
  const [outputs, setOutputs] = useState(strip(act?.outputs));
  const [needsApproval, setNeedsApproval] = useState(act?.needs_approval ?? true);
  const [active, setActive] = useState(act?.active ?? true);
  const tradesmen = useTradesmen(c.id).data ?? [];
  const [tradesmanId, setTradesmanId] = useState(act?.tradesman_id ?? "");
  const [cooldown, setCooldown] = useState(act?.cooldown_days ?? 0);
  const nz = (m: Record<string, number>) => Object.fromEntries(Object.entries(m).filter(([, v]) => v > 0));
  const body = () => ({
    name,
    description,
    costs: nz(costs),
    rewards: nz(rewards),
    inputs,
    outputs,
    needs_approval: needsApproval,
    active,
    tradesman_id: tradesmanId || null,
    cooldown_days: cooldown,
  });
  const save = useAction(() => (act ? api.patch(`/downtime-activities/${act.id}`, body()) : api.post(`/campaigns/${c.id}/downtime-activities`, { ...body(), kind })), INV);
  const del = useAction(() => api.del(`/downtime-activities/${act!.id}`), INV);
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        <input className="input min-w-48 flex-1" placeholder="Name, e.g. Training or Brew a healing potion" value={name} onChange={(e) => setName(e.target.value)} />
        <select className="input" aria-label="Kind" value={kind} disabled={!!act} onChange={(e) => setKind(e.target.value as DowntimeActivity["kind"])}>
          <option value="activity">Activity</option>
          <option value="craft">Crafting recipe</option>
        </select>
      </div>
      <textarea className="input w-full" rows={2} placeholder="What it is and how it works (optional)" value={description} onChange={(e) => setDescription(e.target.value)} />
      <CoinInputs label="Costs" value={costs} curs={curs} onChange={setCosts} />
      <div>
        <span className="text-ink-500">Items used up</span>
        <ItemLines lines={inputs} items={items} onChange={setInputs} label="Add an item it uses" />
      </div>
      <div>
        <span className="text-ink-500">Items it makes{kind === "craft" && " (at least one)"}</span>
        <ItemLines lines={outputs} items={items} onChange={setOutputs} label="Add an item it makes" />
      </div>
      <CoinInputs label="Gives" value={rewards} curs={curs} onChange={setRewards} />
      <div className="flex flex-wrap items-center gap-2">
        <select className="input w-72" aria-label="Offered by" value={tradesmanId} onChange={(e) => setTradesmanId(e.target.value)}>
          <option value="">Anywhere (no tradesman needed)</option>
          {tradesmen.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name} ({t.trade || "tradesman"}, {t.hub_name})
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1">
          Once every <input className="input w-16" type="number" min={0} max={365} value={cooldown} onChange={(e) => setCooldown(Math.max(0, +e.target.value))} /> days
          <span className="text-xs text-ink-500">(0 = any time)</span>
        </label>
      </div>
      <div className="flex flex-wrap gap-4">
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={needsApproval} onChange={(e) => setNeedsApproval(e.target.checked)} /> A DM approves each one
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Players can see it
        </label>
      </div>
      {!needsApproval && <p className="text-xs text-ink-500">Without approval, it happens as soon as a player asks, if they can afford it.</p>}
      <div className="flex flex-wrap gap-2">
        <button
          className="btn btn-primary"
          disabled={!name.trim() || (kind === "craft" && outputs.length === 0) || save.isPending}
          onClick={() => save.mutate(undefined, { onSuccess: onDone })}
        >
          Save
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
        {act && (
          <button className="btn text-blood-600" onClick={() => window.confirm(`Delete ${act.name}? Past requests keep its name.`) && del.mutate(undefined, { onSuccess: onDone })}>
            Delete
          </button>
        )}
      </div>
      <ErrorText error={save.error ?? del.error} />
    </div>
  );
}

/** Activities offered by tradesmen, grouped by hub and then by tradesman. */
function byHub(acts: DowntimeActivity[]): [string, [string, DowntimeActivity[]][]][] {
  const hubs = new Map<string, Map<string, DowntimeActivity[]>>();
  for (const a of acts.filter((x) => x.tradesman_id)) {
    const h = hubs.get(a.hub_name ?? "?") ?? new Map<string, DowntimeActivity[]>();
    h.set(a.tradesman_name ?? "?", [...(h.get(a.tradesman_name ?? "?") ?? []), a]);
    hubs.set(a.hub_name ?? "?", h);
  }
  return [...hubs].sort((x, y) => x[0].localeCompare(y[0])).map(([h, m]) => [h, [...m].sort((x, y) => x[0].localeCompare(y[0]))]);
}

/** Where a character is staying between adventures: the hub they ended their last session in. */
export function LocationPicker({ c, ch }: { c: Campaign; ch: Character }) {
  const hubs = useHubs(c.id).data ?? [];
  const set = useAction((hub_id: string | null) => api.put(`/characters/${ch.id}/location`, { hub_id }), [["characters"], ["downtime"]]);
  return (
    <label className="flex flex-wrap items-center gap-2 text-sm">
      <span>
        <strong>{ch.name}</strong> is staying in
      </span>
      <select className="input w-48 py-0.5" value={ch.location_hub_id ?? ""} disabled={set.isPending} onChange={(e) => set.mutate(e.target.value || null)}>
        <option value="">Nowhere in particular</option>
        {hubs.map((h) => (
          <option key={h.id} value={h.id}>
            {h.name}
          </option>
        ))}
      </select>
      <ErrorText error={set.error} />
    </label>
  );
}

function Staying({ c }: { c: Campaign }) {
  const chars = (useCharacters(c.id, { mine: true, status: "active" }).data ?? []).filter((x) => !x.is_placeholder);
  if (chars.length === 0) return null;
  return (
    <section className="card space-y-1">
      <h2 className="font-display text-lg">Where you're staying</h2>
      <p className="text-xs text-ink-500">Set the town you ended your last session in. You can work with the tradesmen there.</p>
      {chars.map((x) => (
        <LocationPicker key={x.id} c={c} ch={x} />
      ))}
    </section>
  );
}

function TradesmenAdmin({ c }: { c: Campaign }) {
  const list = useTradesmen(c.id).data ?? [];
  const hubs = useHubs(c.id).data ?? [];
  const presets = useQuery({ queryKey: ["tradesman-presets"], queryFn: () => api.get<TradesmanPreset[]>("/tradesman-presets") }).data ?? [];
  const [open, setOpen] = useState(false);
  const [hubId, setHubId] = useState("");
  const [name, setName] = useState("");
  const [preset, setPreset] = useState("");
  const [trade, setTrade] = useState("");
  const p = presets.find((x) => x.key === preset);
  const add = useAction(
    () => api.post(`/campaigns/${c.id}/tradesmen`, { hub_id: hubId, name, preset: preset || null, trade: trade || (p?.trade ?? "") }),
    INV,
  );
  const toggle = useAction((t: Tradesman) => api.patch(`/tradesmen/${t.id}`, { active: !t.active }), INV);
  const del = useAction((t: Tradesman) => api.del(`/tradesmen/${t.id}`), INV);
  return (
    <section className="card space-y-2 text-sm">
      <div className="flex items-center gap-2">
        <h2 className="font-display text-lg">Tradesmen</h2>
        <button className="btn ml-auto" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Add a tradesman"}
        </button>
      </div>
      <p className="text-xs text-ink-500">
        Smiths, alchemists, sages and others in your hubs. Characters can only work with them while staying in that hub. Players see them once the hub is
        discovered.
      </p>
      {open && (
        <div className="space-y-2 rounded border border-moss-600/40 p-2">
          <div className="flex flex-wrap gap-2">
            <select className="input w-48" aria-label="Hub" value={hubId} onChange={(e) => setHubId(e.target.value)}>
              <option value="">Which hub?</option>
              {hubs.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
            <input className="input min-w-40 flex-1" placeholder="Name, e.g. Old Maud" value={name} onChange={(e) => setName(e.target.value)} />
            <select className="input w-56" aria-label="Start from" value={preset} onChange={(e) => setPreset(e.target.value)}>
              <option value="">No ready-made activities</option>
              {presets.map((x) => (
                <option key={x.key} value={x.key}>
                  {x.trade}
                </option>
              ))}
            </select>
            {!preset && <input className="input w-40" placeholder="Trade, e.g. Tanner" value={trade} onChange={(e) => setTrade(e.target.value)} />}
          </div>
          {p && (
            <p className="text-xs text-ink-600">
              {p.description} Comes with: {p.activities.join("; ")}. You can change or delete these afterwards.
            </p>
          )}
          <button
            className="btn btn-primary"
            disabled={!hubId || !name.trim() || add.isPending}
            onClick={() =>
              add.mutate(undefined, {
                onSuccess: () => {
                  setName("");
                  setPreset("");
                  setTrade("");
                  setOpen(false);
                },
              })
            }
          >
            Add
          </button>
          <ErrorText error={add.error} />
        </div>
      )}
      {list.length > 0 && (
        <ul className="space-y-1">
          {list.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-2">
              <span className={t.active ? "" : "text-ink-500 line-through"}>
                <strong>{t.name}</strong>
                {t.trade && `, ${t.trade.toLowerCase()}`} <span className="text-ink-500">in {t.hub_name}</span>
              </span>
              <button className="ml-auto text-xs underline" onClick={() => toggle.mutate(t)}>
                {t.active ? "Away" : "Back"}
              </button>
              <button className="text-xs text-blood-600" onClick={() => window.confirm(`Remove ${t.name} and their activities?`) && del.mutate(t)}>
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <ErrorText error={toggle.error ?? del.error} />
    </section>
  );
}
