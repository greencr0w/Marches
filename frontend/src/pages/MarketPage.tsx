import { useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { Downtime } from "../components/Downtime";
import { MarketImport } from "../components/MarketImport";
import { GrantForm, ItemBadges, TxnList, price } from "../components/Inventory";
import { Shops } from "../components/Shops";
import { Trades } from "../components/Trades";
import { ItemIcon } from "../components/Inventory";
import { Empty, ErrorText, PageHeader, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useCharacters, useCurrencies, useEconomyActivity, useItems, useLootTables } from "../lib/queries";
import type { Campaign, Item, LootLine, LootRoll, LootTable } from "../lib/types";

type Tab = "shops" | "trades" | "downtime" | "catalogue" | "loot" | "activity" | "import";

export default function MarketPage() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab | null) ?? "shops";
  const setTab = (t: Tab) => setParams(t === "shops" ? {} : { tab: t }, { replace: true });
  const tabs: [Tab, string][] = [["shops", "Shops"], ["trades", "Trades"], ["downtime", "Downtime"], ["catalogue", "Item catalogue"], ...(isDm ? ([["loot", "Loot tables"], ["activity", "Activity"], ["import", "Import"]] as [Tab, string][]) : [])];
  return (
    <div className="page">
      <PageHeader icon="swap-bag" title="Market">
        {isDm ? "Shops, trades, downtime and the item catalogue behind them." : "Buy, sell, trade with the party, and spend your time between sessions."}
      </PageHeader>
      <Tabs label="Market" value={tab} onChange={setTab} tabs={tabs} />
      {tab === "shops" && <Shops c={c} isDm={isDm} />}
      {tab === "trades" && <Trades c={c} isDm={isDm} />}
      {tab === "downtime" && <Downtime c={c} isDm={isDm} />}
      {tab === "catalogue" && <Catalogue c={c} isDm={isDm} />}
      {tab === "loot" && isDm && <LootTables c={c} />}
      {tab === "activity" && isDm && <Activity c={c} />}
      {tab === "import" && isDm && <MarketImport cid={c.id} isAdmin={c.my_role === "admin"} />}
    </div>
  );
}

// ---- catalogue --------------------------------------------------------------

const RARITIES = ["", "common", "uncommon", "rare", "very rare", "legendary", "artifact"];
const CATEGORIES = ["gear", "weapon", "armour", "potion", "scroll", "wondrous", "tool", "treasure", "trade good"];

const blank = (): Omit<Item, "id" | "archived"> => ({
  name: "",
  category: "gear",
  rarity: "",
  description: "",
  value: 0,
  value_currency: "gp",
  attunement: false,
  consumable: false,
  dm_only: false,
});

function Catalogue({ c, isDm }: { c: Campaign; isDm: boolean }) {
  const [archived, setArchived] = useState(false);
  const items = useItems(c.id, archived);
  const curs = useCurrencies(c.id).data ?? [];
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const list = (items.data ?? []).filter((i) => !q || `${i.name} ${i.category} ${i.rarity}`.toLowerCase().includes(q.toLowerCase()));

  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-xl">Item catalogue</h2>
        <input className="input ml-auto w-48" placeholder="Search items…" value={q} onChange={(e) => setQ(e.target.value)} />
        {isDm && (
          <>
            <label className="flex items-center gap-1 text-sm">
              <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Show archived
            </label>
            <button className="btn btn-primary" onClick={() => setAdding(!adding)}>
              New item
            </button>
          </>
        )}
      </div>
      {adding && <ItemForm cid={c.id} onDone={() => setAdding(false)} />}
      {!isDm && <p className="text-sm text-ink-500">Things known in this world and what they're usually worth. Shops set their own prices.</p>}
      {list.length === 0 ? (
        <Empty>{items.isLoading ? "Loading…" : "No items yet."}</Empty>
      ) : (
        <ul className="divide-y divide-ink-700/10 text-sm">
          {list.map((i) => (
            <li key={i.id} className={`py-1.5 ${i.archived ? "opacity-60" : ""}`}>
              <div className="flex flex-wrap items-center gap-2">
                <ItemIcon item={i} />
                <button className="text-left font-medium hover:underline" aria-expanded={open === i.id} onClick={() => setOpen(open === i.id ? null : i.id)}>
                  {i.name}
                </button>
                <ItemBadges item={i} />
                {i.archived && <span className="badge badge-plain">Archived</span>}
                <span className="ml-auto text-xs text-ink-500">{i.category}</span>
                <span className="w-24 text-right tabular-nums">{i.value > 0 ? price(i.value, i.value_currency, curs) : "—"}</span>
              </div>
              {open === i.id &&
                (isDm ? (
                  <ItemForm cid={c.id} item={i} onDone={() => setOpen(null)} />
                ) : (
                  i.description && <p className="mt-1 rounded bg-parchment-100 p-2 whitespace-pre-line">{i.description}</p>
                ))}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ItemForm({ cid, item, onDone }: { cid: string; item?: Item; onDone: () => void }) {
  const curs = (useCurrencies(cid).data ?? []).filter((x) => x.key !== "xp");
  const [f, setF] = useState(item ?? blank());
  const inv = [["items", cid], ["characters"]];
  const save = useAction(() => (item ? api.patch(`/items/${item.id}`, f) : api.post(`/campaigns/${cid}/items`, f)), inv);
  const archive = useAction(() => api.patch(`/items/${item!.id}`, { archived: !item!.archived }), inv);
  const del = useAction(() => api.del(`/items/${item!.id}`), inv);
  const set = (k: keyof typeof f, v: unknown) => setF({ ...f, [k]: v });
  return (
    <div className="mt-2 space-y-2 rounded bg-parchment-100 p-3 text-sm">
      <div className="flex flex-wrap gap-2">
        <input className="input min-w-48 flex-1" placeholder="Name" value={f.name} onChange={(e) => set("name", e.target.value)} />
        <input className="input w-36" list="item-categories" placeholder="Category" value={f.category} onChange={(e) => set("category", e.target.value)} />
        <datalist id="item-categories">
          {CATEGORIES.map((x) => (
            <option key={x} value={x} />
          ))}
        </datalist>
        <select className="input w-32" value={f.rarity} aria-label="Rarity" onChange={(e) => set("rarity", e.target.value)}>
          {RARITIES.map((r) => (
            <option key={r} value={r}>
              {r || "No rarity"}
            </option>
          ))}
        </select>
      </div>
      <textarea className="input h-20 w-full" placeholder="Description" value={f.description} onChange={(e) => set("description", e.target.value)} />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1">
          Value <input className="input w-24" type="number" min={0} value={f.value} onChange={(e) => set("value", +e.target.value)} />
        </label>
        <select className="input w-28" value={f.value_currency} aria-label="Value currency" onChange={(e) => set("value_currency", e.target.value)}>
          {curs.map((x) => (
            <option key={x.key} value={x.key}>
              {x.name}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={f.consumable} onChange={(e) => set("consumable", e.target.checked)} /> Used up when used
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={f.attunement} onChange={(e) => set("attunement", e.target.checked)} /> Needs attunement
        </label>
        <label className="flex items-center gap-1" title="Players don't see it in the catalogue until a character has one">
          <input type="checkbox" checked={f.dm_only} onChange={(e) => set("dm_only", e.target.checked)} /> Hidden from players
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={!f.name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          {item ? "Save" : "Add to catalogue"}
        </button>
        {item && (
          <>
            <button className="btn" onClick={() => archive.mutate(undefined, { onSuccess: onDone })}>
              {item.archived ? "Bring back" : "Archive"}
            </button>
            <button className="btn btn-danger" onClick={() => window.confirm(`Delete ${item.name}?`) && del.mutate(undefined, { onSuccess: onDone })}>
              Delete
            </button>
          </>
        )}
      </div>
      <ErrorText error={save.error ?? archive.error ?? del.error} />
    </div>
  );
}

// ---- loot tables ------------------------------------------------------------

function LootTables({ c }: { c: Campaign }) {
  const tables = useLootTables(c.id).data ?? [];
  const [editing, setEditing] = useState<LootTable | "new" | null>(null);
  return (
    <section className="space-y-3">
      <div className="card flex flex-wrap items-center gap-2">
        <p className="flex-1 text-sm text-ink-500">
          Roll a table to suggest treasure, then hand it to a character. Lines marked Always come every time; the rest are picked by weight, once
          per roll.
        </p>
        <button className="btn btn-primary" onClick={() => setEditing("new")}>
          New loot table
        </button>
      </div>
      {editing && <TableEditor c={c} table={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />}
      {tables.length === 0 && !editing && <Empty>No loot tables yet.</Empty>}
      {tables.map((t) => (
        <TableCard key={t.id} c={c} t={t} onEdit={() => setEditing(t)} />
      ))}
    </section>
  );
}

function TableCard({ c, t, onEdit }: { c: Campaign; t: LootTable; onEdit: () => void }) {
  const items = useItems(c.id).data ?? [];
  const chars = useCharacters(c.id, { status: "active" }).data ?? [];
  const [result, setResult] = useState<{ n: number; roll: LootRoll } | null>(null);
  const [to, setTo] = useState("");
  const roll = useAction(() => api.post<LootRoll>(`/loot-tables/${t.id}/roll`), []);
  const ch = chars.find((x) => x.id === to);
  const name = (id: string) => items.find((i) => i.id === id)?.name ?? "?";
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{t.name}</h3>
        <span className="text-xs text-ink-500">
          {t.lines.length} lines · {t.rolls} {t.rolls === 1 ? "pick" : "picks"}
        </span>
        <button className="btn ml-auto" onClick={onEdit}>
          Edit
        </button>
        <button className="btn btn-primary" disabled={roll.isPending} onClick={() => roll.mutate(undefined, { onSuccess: (r) => setResult({ n: (result?.n ?? 0) + 1, roll: r }) })}>
          Roll
        </button>
      </div>
      {t.description && <p className="text-ink-500">{t.description}</p>}
      {result && (
        <div className="space-y-2 rounded bg-parchment-100 p-2">
          <p>
            <span className="font-medium">Rolled: </span>
            {[...result.roll.items.map((i) => `${i.quantity} × ${name(i.item_id)}`), ...Object.entries(result.roll.currencies).map(([k, v]) => `${v} ${k}`)].join(", ") ||
              "nothing"}
          </p>
          <select className="input w-56" value={to} aria-label="Give to" onChange={(e) => setTo(e.target.value)}>
            <option value="">Give to…</option>
            {chars.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
                {x.owner_name ? ` (${x.owner_name})` : ""}
              </option>
            ))}
          </select>
          {/* Keyed by roll so a new roll starts a fresh form. */}
          <GrantForm key={result.n} campaign={c} ch={ch} initial={result.roll} loot open onDone={() => setResult(null)} />
        </div>
      )}
      <ErrorText error={roll.error} />
    </div>
  );
}

function TableEditor({ c, table, onDone }: { c: Campaign; table?: LootTable; onDone: () => void }) {
  const items = useItems(c.id).data ?? [];
  const curs = (useCurrencies(c.id).data ?? []).filter((x) => x.key !== "xp");
  const [name, setName] = useState(table?.name ?? "");
  const [description, setDescription] = useState(table?.description ?? "");
  const [rolls, setRolls] = useState(table?.rolls ?? 1);
  const [lines, setLines] = useState<LootLine[]>(table?.lines ?? []);
  const inv = [["loot-tables", c.id]];
  const body = () => ({ name, description, rolls, lines: lines.map(({ id: _id, item_name: _n, ...l }) => l) });
  const save = useAction(() => (table ? api.put(`/loot-tables/${table.id}`, body()) : api.post(`/campaigns/${c.id}/loot-tables`, body())), inv);
  const del = useAction(() => api.del(`/loot-tables/${table!.id}`), inv);
  const setLine = (n: number, patch: Partial<LootLine>) => setLines(lines.map((l, i) => (i === n ? { ...l, ...patch } : l)));
  const add = (v: string) => {
    if (!v) return;
    const [kind, id] = v.split(":");
    setLines([...lines, { item_id: kind === "i" ? id : null, currency: kind === "c" ? id : null, min_qty: 1, max_qty: 1, weight: 1, always: false }]);
  };
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        <input className="input min-w-48 flex-1" placeholder="Table name, e.g. Goblin pockets" value={name} onChange={(e) => setName(e.target.value)} />
        <label className="flex items-center gap-1">
          Picks per roll <input className="input w-16" type="number" min={0} max={50} value={rolls} onChange={(e) => setRolls(+e.target.value)} />
        </label>
      </div>
      <input className="input w-full" placeholder="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} />
      <table className="w-full">
        <thead className="text-left text-xs text-ink-500 uppercase">
          <tr>
            <th>What</th>
            <th>Min</th>
            <th>Max</th>
            <th>Weight</th>
            <th>Always</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {lines.map((l, n) => {
            const label = l.item_id ? (items.find((i) => i.id === l.item_id)?.name ?? l.item_name ?? "?") : (curs.find((x) => x.key === l.currency)?.name ?? l.currency);
            return (
              <tr key={n}>
                <td className="py-1 pr-2">{label}</td>
                <td className="pr-2">
                  <input className="input w-20" type="number" min={0} aria-label={`Min ${label}`} value={l.min_qty} onChange={(e) => setLine(n, { min_qty: +e.target.value })} />
                </td>
                <td className="pr-2">
                  <input className="input w-20" type="number" min={0} aria-label={`Max ${label}`} value={l.max_qty} onChange={(e) => setLine(n, { max_qty: +e.target.value })} />
                </td>
                <td className="pr-2">
                  <input className="input w-20" type="number" min={0} aria-label={`Weight of ${label}`} disabled={l.always} value={l.weight} onChange={(e) => setLine(n, { weight: +e.target.value })} />
                </td>
                <td className="pr-2">
                  <input type="checkbox" aria-label={`Always include ${label}`} checked={l.always} onChange={(e) => setLine(n, { always: e.target.checked })} />
                </td>
                <td>
                  <button className="text-blood-600" aria-label={`Remove ${label}`} onClick={() => setLines(lines.filter((_, i) => i !== n))}>
                    ✕
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <select className="input w-64" value="" aria-label="Add a line" onChange={(e) => add(e.target.value)}>
        <option value="">Add a line…</option>
        <optgroup label="Coins">
          {curs.map((x) => (
            <option key={x.key} value={`c:${x.key}`}>
              {x.name}
            </option>
          ))}
        </optgroup>
        <optgroup label="Items">
          {items.map((i) => (
            <option key={i.id} value={`i:${i.id}`}>
              {i.name}
            </option>
          ))}
        </optgroup>
      </select>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          Save table
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
        {table && (
          <button className="btn btn-danger" onClick={() => window.confirm(`Delete ${table.name}?`) && del.mutate(undefined, { onSuccess: onDone })}>
            Delete
          </button>
        )}
      </div>
      <ErrorText error={save.error ?? del.error} />
    </div>
  );
}

// ---- activity ---------------------------------------------------------------

function Activity({ c }: { c: Campaign }) {
  const txns = useEconomyActivity(c.id).data ?? [];
  const curs = useCurrencies(c.id).data ?? [];
  const chars = useCharacters(c.id).data ?? [];
  const who = (id: string | null) => chars.find((x) => x.id === id)?.name ?? "";
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="text-xl">Economy activity</h2>
      <p className="text-ink-500">Every hand-out, purchase, sale and trade, newest first. Reverse puts items and coins back and keeps both lines in the history.</p>
      <TxnList txns={txns} curs={curs} campaign={c} canReverse showWho={(t) => who(t.character_id)} />
    </section>
  );
}
