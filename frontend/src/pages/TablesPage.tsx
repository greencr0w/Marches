import { useMemo, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { entriesText, KIND_LABEL, parseEntries, RollResult, useRandomRolls, useRandomTables } from "../components/RandomTables";
import { Empty, ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useHubs, useTiles } from "../lib/queries";
import { relative } from "../lib/time";
import type { Campaign, RandomRoll, RandomTable, RandomTableKind } from "../lib/types";

const KINDS: RandomTableKind[] = ["encounter", "weather", "rumour", "other"];
const INV = [["random-tables"]];

export default function TablesPage() {
  const c = useOutletContext<Campaign>();
  const tables = useRandomTables(c.id).data ?? [];
  const rolls = useRandomRolls(c.id).data ?? [];
  const [editing, setEditing] = useState<RandomTable | "new" | null>(null);
  return (
    <div className="mx-auto grid max-w-6xl gap-4 p-4 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="font-display text-2xl">Random tables</h1>
          <button className="btn ml-auto" onClick={() => setEditing("new")}>
            New table
          </button>
        </div>
        <p className="text-sm text-ink-600">
          Only DMs see these. Limit a table to some terrain or to the area round a hub, and “Roll for this hex” on the world map rolls the tables that
          fit. Write <code>{"{2d6}"}</code> in an entry to roll dice, and <code>[[Table name]]</code> to roll on another table.
        </p>
        {editing && <TableEditor c={c} table={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />}
        {tables.length === 0 && !editing && <Empty>No tables yet. Start with encounters for your most common terrain.</Empty>}
        {KINDS.filter((k) => tables.some((t) => t.kind === k)).map((k) => (
          <section key={k} className="space-y-2">
            <h2 className="font-display text-lg">{KIND_LABEL[k]}</h2>
            {tables
              .filter((t) => t.kind === k)
              .map((t) => (
                <TableCard key={t.id} c={c} t={t} onEdit={() => setEditing(t)} />
              ))}
          </section>
        ))}
      </div>
      <aside className="card h-fit space-y-2 text-sm">
        <h2 className="font-display text-lg">Recent rolls</h2>
        {rolls.length === 0 && <p className="text-ink-500">Nothing rolled yet.</p>}
        {rolls.map((x) => (
          <LogRow key={x.id} cid={c.id} x={x} />
        ))}
      </aside>
    </div>
  );
}

function LogRow({ cid, x }: { cid: string; x: RandomRoll }) {
  return (
    <div className="border-t border-parchment-200 pt-1 first:border-0 first:pt-0">
      <RollResult cid={cid} x={x} />
      <div className="text-xs text-ink-500">
        {relative(x.created_at)}
        {x.map_id && ` · hex ${x.hex_label ?? `${x.q},${x.r}`}`}
      </div>
    </div>
  );
}

function TableCard({ c, t, onEdit }: { c: Campaign; t: RandomTable; onEdit: () => void }) {
  const roll = useAction(() => api.post<RandomRoll>(`/random-tables/${t.id}/roll`, {}), [["random-tables", "rolls", c.id]]);
  const total = t.entries.reduce((n, e) => n + e.weight, 0);
  const where = [t.terrains.length ? t.terrains.join(", ") : "", t.hub_name ? `within ${t.hub_radius} hexes of ${t.hub_name}` : ""].filter(Boolean).join(", ");
  return (
    <div className="card space-y-1 text-sm">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="font-display text-base">{t.name}</h3>
        <span className="text-xs text-ink-500">
          {t.entries.length} entries{t.chance < 100 && ` · ${t.chance}% chance anything happens`} · {where || "anywhere"}
        </span>
        <button className="ml-auto text-xs underline" onClick={onEdit}>
          Edit
        </button>
      </div>
      {t.description && <p className="text-ink-600">{t.description}</p>}
      <details>
        <summary className="cursor-pointer text-xs text-ink-500">Entries</summary>
        <ul className="mt-1 space-y-0.5">
          {t.entries.map((e, i) => (
            <li key={i} className="flex gap-2">
              <span className="w-10 shrink-0 text-right text-xs text-ink-500 tabular-nums">{total ? Math.round((100 * e.weight) / total) : 0}%</span>
              <span>{e.text}</span>
            </li>
          ))}
        </ul>
      </details>
      <div className="flex flex-wrap items-start gap-2">
        <button className="btn px-2 py-0.5" disabled={roll.isPending || t.entries.length === 0} onClick={() => roll.mutate(undefined)}>
          Roll
        </button>
        {roll.data && (
          <div className="flex-1 rounded bg-parchment-200 px-2 py-1">
            <RollResult cid={c.id} x={roll.data} />
          </div>
        )}
      </div>
      <ErrorText error={roll.error} />
    </div>
  );
}

function TableEditor({ c, table, onDone }: { c: Campaign; table?: RandomTable; onDone: () => void }) {
  const tiles = useTiles(c.id).data ?? [];
  const hubs = useHubs(c.id).data ?? [];
  const categories = useMemo(() => [...new Set(tiles.map((t) => t.category))].sort(), [tiles]);
  const [name, setName] = useState(table?.name ?? "");
  const [kind, setKind] = useState<RandomTableKind>(table?.kind ?? "encounter");
  const [description, setDescription] = useState(table?.description ?? "");
  const [chance, setChance] = useState(table?.chance ?? 100);
  const [entries, setEntries] = useState(entriesText(table?.entries ?? []));
  const [terrains, setTerrains] = useState<string[]>(table?.terrains ?? []);
  const [hubId, setHubId] = useState(table?.hub_id ?? "");
  const [radius, setRadius] = useState(table?.hub_radius ?? 3);
  const body = () => ({ name, kind, description, chance, entries: parseEntries(entries), terrains, hub_id: hubId || null, hub_radius: radius });
  const save = useAction(() => (table ? api.put(`/random-tables/${table.id}`, body()) : api.post(`/campaigns/${c.id}/random-tables`, body())), INV);
  const del = useAction(() => api.del(`/random-tables/${table!.id}`), INV);
  const toggle = (t: string) => setTerrains(terrains.some((x) => x.toLowerCase() === t.toLowerCase()) ? terrains.filter((x) => x.toLowerCase() !== t.toLowerCase()) : [...terrains, t]);
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        <input className="input min-w-48 flex-1" placeholder="Name, e.g. Forest encounters" value={name} onChange={(e) => setName(e.target.value)} />
        <select className="input w-40" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value as RandomTableKind)}>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {KIND_LABEL[k]}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1">
          Chance anything happens
          <input className="input w-16" type="number" min={1} max={100} value={chance} onChange={(e) => setChance(Math.min(100, Math.max(1, +e.target.value)))} />%
        </label>
      </div>
      <input className="input w-full" placeholder="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} />
      <label className="block">
        <span className="text-ink-500">Entries, one per line. Start a line with “3:” to make it three times as likely.</span>
        <textarea
          className="input mt-1 w-full font-mono text-xs"
          rows={8}
          placeholder={"3: {1d6+2} wolves, hungry\n2: A lost merchant and [[Merchant wares]]\nAn owlbear's den"}
          value={entries}
          onChange={(e) => setEntries(e.target.value)}
        />
      </label>
      <div>
        <span className="text-ink-500">Terrain (none ticked = everywhere)</span>
        <div className="mt-1 flex flex-wrap gap-2">
          {categories.map((cat) => (
            <label key={cat} className="flex items-center gap-1">
              <input type="checkbox" checked={terrains.some((x) => x.toLowerCase() === cat.toLowerCase())} onChange={() => toggle(cat)} />
              {cat}
            </label>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-ink-500">Around a hub</span>
        <select className="input w-48" aria-label="Hub" value={hubId} onChange={(e) => setHubId(e.target.value)}>
          <option value="">Anywhere</option>
          {hubs.map((h) => (
            <option key={h.id} value={h.id} disabled={!h.hex_id}>
              {h.name}
              {!h.hex_id ? " (not on the map)" : ""}
            </option>
          ))}
        </select>
        {hubId && (
          <label className="flex items-center gap-1">
            within <input className="input w-16" type="number" min={0} max={50} value={radius} onChange={(e) => setRadius(+e.target.value)} /> hexes
          </label>
        )}
      </div>
      {hubId && <p className="text-xs text-ink-500">Near the hub, this table is rolled instead of the general ones of the same kind.</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          Save table
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
        {table && (
          <button className="btn text-blood-600" onClick={() => window.confirm(`Delete ${table.name}?`) && del.mutate(undefined, { onSuccess: onDone })}>
            Delete
          </button>
        )}
      </div>
      <ErrorText error={save.error ?? del.error} />
    </div>
  );
}
