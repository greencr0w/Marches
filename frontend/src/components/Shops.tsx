import { useFactions } from "../pages/FactionsPage";
import { useState } from "react";
import { api } from "../lib/api";
import { useSearchParams } from "react-router-dom";
import { useAction, useCharacters, useCurrencies, useHubs, useInventory, useItems, useMe, useQuotes, useRequestId, useShops } from "../lib/queries";
import type { Campaign, Character, Currency, Shop, StockLine } from "../lib/types";
import { ItemBadges, ItemIcon, curLabel, price } from "./Inventory";
import { fmt } from "./Ledger";
import { Empty, ErrorText } from "./ui";

/** Every shop in the campaign. Players buy and sell as one of their active characters. */
export function Shops({ c, isDm }: { c: Campaign; isDm: boolean }) {
  const shops = useShops(c.id);
  const me = useMe().data!;
  const curs = useCurrencies(c.id).data ?? [];
  const chars = (useCharacters(c.id, { status: "active" }).data ?? []).filter((x) => isDm || x.owner_id === me.id);
  const [asId, setAs] = useState("");
  const [adding, setAdding] = useState(false);
  const as = chars.find((x) => x.id === asId) ?? (isDm ? undefined : chars[0]);
  const hubs = useHubs(c.id).data ?? [];
  const [params, setParams] = useSearchParams();
  const hubFilter = params.get("hub") ?? "";
  const setHub = (h: string) => {
    const next = new URLSearchParams(params);
    if (h) next.set("hub", h);
    else next.delete("hub");
    setParams(next, { replace: true });
  };
  const list = (shops.data ?? []).filter((s) => !hubFilter || (hubFilter === "none" ? !s.hub_id : s.hub_id === hubFilter));

  return (
    <section className="space-y-3">
      <div className="card flex flex-wrap items-center gap-2 text-sm">
        <label className="flex items-center gap-2">
          Shopping as
          <select className="input w-56" value={as?.id ?? ""} onChange={(e) => setAs(e.target.value)}>
            {(isDm || !as) && <option value="">{chars.length ? "Choose a character…" : "No active characters"}</option>}
            {chars.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
                {isDm && x.owner_name ? ` (${x.owner_name})` : ""}
              </option>
            ))}
          </select>
        </label>
        {as && <Purse ch={as} curs={curs} />}
        {hubs.length > 0 && (
          <select className="input w-48" aria-label="Filter by hub" value={hubFilter} onChange={(e) => setHub(e.target.value)}>
            <option value="">All places</option>
            {hubs.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
            <option value="none">Not in a hub</option>
          </select>
        )}
        {isDm && (
          <button className="btn btn-primary ml-auto" onClick={() => setAdding(!adding)}>
            New shop
          </button>
        )}
      </div>
      {adding && <ShopForm cid={c.id} onDone={() => setAdding(false)} />}
      {shops.data && list.length === 0 && !adding && <Empty icon="swap-bag">{isDm ? "No shops yet. Add one, then stock it from the item catalogue." : "No shops are open to you yet."}</Empty>}
      {list.map((s) => (
        <ShopCard key={s.id} c={c} s={s} as={as} isDm={isDm} curs={curs} />
      ))}
    </section>
  );
}

function Purse({ ch, curs }: { ch: Character; curs: Currency[] }) {
  const coins = Object.entries(ch.balances ?? {}).filter(([k, v]) => k !== "xp" && v);
  return (
    <span className="text-ink-500">
      Purse: {coins.length ? coins.map(([k, v]) => `${fmt(v)} ${k === "gp" ? "gp" : curLabel(k, curs)}`).join(", ") : "empty"}
    </span>
  );
}

function ShopCard({ c, s, as, isDm, curs }: { c: Campaign; s: Shop; as?: Character; isDm: boolean; curs: Currency[] }) {
  const [editing, setEditing] = useState(false);
  const [selling, setSelling] = useState(false);
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-2xl leading-tight">{s.name}</h3>
        {s.hub_name && <span className="badge badge-plain">{s.hub_name}</span>}
        {s.keeper && <span className="text-ink-700">kept by {s.keeper}</span>}
        {!s.is_open && <span className="badge badge-bad">Closed</span>}
        {!s.visible && <span className="badge badge-secret">Hidden from players</span>}
        <span className="ml-auto" />
        {s.buys_items && s.is_open && as && (
          <button className="btn" onClick={() => setSelling(!selling)}>
            {selling ? "Close" : "Sell here"}
          </button>
        )}
        {isDm && (
          <button className="btn" onClick={() => setEditing(!editing)}>
            {editing ? "Done" : "Edit shop"}
          </button>
        )}
      </div>
      {s.description && <p className="whitespace-pre-line text-ink-700">{s.description}</p>}
      {editing && <ShopForm cid={c.id} shop={s} onDone={() => setEditing(false)} />}
      {selling && as && <SellPanel s={s} ch={as} curs={curs} />}
      {s.stock.length === 0 ? (
        <Empty>Nothing on the shelves.</Empty>
      ) : (
        <ul className="divide-y divide-ink-700/10">
          {s.stock.map((line) => (
            <StockRow key={line.id} s={s} line={line} as={as} editing={editing} curs={curs} />
          ))}
        </ul>
      )}
      {editing && <AddStock c={c} s={s} />}
      {s.faction_id && <p className="text-xs text-ink-500">Prices here depend on your standing with this shop's faction.</p>}
      {s.buys_items && <p className="text-xs text-ink-500">Buys things back at {s.sell_rate}% of its own price, or of the listed value.</p>}
    </div>
  );
}

function StockRow({ s, line, as, editing, curs }: { s: Shop; line: StockLine; as?: Character; editing: boolean; curs: Currency[] }) {
  const [open, setOpen] = useState(false);
  const [qty, setQty] = useState(1);
  const [rid, renew] = useRequestId();
  const [p, setP] = useState(line.price);
  const [left, setLeft] = useState<string>(line.stock === null ? "" : String(line.stock));
  const inv = [["characters"], ["shops"]];
  const buy = useAction(() => api.post(`/shops/${s.id}/buy`, { character_id: as!.id, stock_id: line.id, quantity: qty, request_id: rid }), inv);
  const save = useAction(() => api.patch(`/shop-stock/${line.id}`, left === "" ? { price: p, unlimited: true } : { price: p, stock: +left }), inv);
  const del = useAction(() => api.del(`/shop-stock/${line.id}`), inv);
  const soldOut = line.stock === 0;
  const max = line.stock ?? 999;
  const afford = (as?.balances?.[line.currency] ?? 0) >= line.price * qty;
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-center gap-2">
        <ItemIcon item={line.item} />
        <button className="text-left font-medium hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>
          {line.item.name}
        </button>
        <ItemBadges item={line.item} />
        <span className="ml-auto text-xs text-ink-500">{line.stock === null ? "" : soldOut ? "Sold out" : `${line.stock} left`}</span>
        {editing ? (
          <>
            <input className="input w-24" type="number" min={0} aria-label={`Price of ${line.item.name}`} value={p} onChange={(e) => setP(+e.target.value)} />
            <span>{line.currency}</span>
            <input className="input w-20" type="number" min={0} placeholder="∞" aria-label={`Stock of ${line.item.name}`} value={left} onChange={(e) => setLeft(e.target.value)} />
            <button className="btn" disabled={save.isPending} onClick={() => save.mutate()}>
              Save
            </button>
            <button className="text-blood-600" aria-label={`Stop selling ${line.item.name}`} onClick={() => del.mutate()}>
              ✕
            </button>
          </>
        ) : (
          <>
            <span className="w-24 text-right font-semibold tabular-nums">{price(line.price, line.currency, curs)}</span>
            {as && s.is_open && !soldOut && (
              <>
                <input
                  className="input w-16"
                  type="number"
                  min={1}
                  max={max}
                  aria-label={`How many ${line.item.name}`}
                  value={qty}
                  onChange={(e) => setQty(Math.max(1, Math.min(max, +e.target.value)))}
                />
                <button
                  className="btn btn-primary"
                  disabled={buy.isPending || !afford}
                  title={afford ? undefined : `${as.name} can't afford that`}
                  onClick={() => buy.mutate(undefined, { onSuccess: () => (renew(), setQty(1)) })}
                >
                  Buy
                </button>
              </>
            )}
          </>
        )}
      </div>
      {open && line.item.description && <p className="mt-1 rounded bg-parchment-100 p-2 whitespace-pre-line">{line.item.description}</p>}
      <ErrorText error={buy.error ?? save.error ?? del.error} />
    </li>
  );
}

function SellPanel({ s, ch, curs }: { s: Shop; ch: Character; curs: Currency[] }) {
  const inv = useInventory(ch.id).data;
  const quotes = useQuotes(s.id, ch.id).data ?? [];
  const offers = (inv?.holdings ?? []).map((h) => ({ ...h, quote: quotes.find((q) => q.item_id === h.item.id) })).filter((h) => h.quote);
  return (
    <div className="space-y-1 rounded bg-parchment-100 p-2">
      <p className="font-medium">What {s.name} would pay {ch.name}</p>
      {offers.length === 0 ? (
        <p className="text-ink-500">Nothing {ch.name} carries interests this shop.</p>
      ) : (
        <ul className="divide-y divide-ink-700/10">
          {offers.map((o) => (
            <SellRow key={o.item.id} s={s} ch={ch} itemId={o.item.id} name={o.item.name} have={o.quantity} each={o.quote!.price} currency={o.quote!.currency} curs={curs} />
          ))}
        </ul>
      )}
    </div>
  );
}

function SellRow(props: { s: Shop; ch: Character; itemId: string; name: string; have: number; each: number; currency: string; curs: Currency[] }) {
  const { s, ch, itemId, name, have, each, currency, curs } = props;
  const [qty, setQty] = useState(1);
  const [rid, renew] = useRequestId();
  const go = useAction(() => api.post(`/shops/${s.id}/sell`, { character_id: ch.id, item_id: itemId, quantity: qty, request_id: rid }), [["characters"]]);
  return (
    <li className="flex flex-wrap items-center gap-2 py-1">
      <span className="flex-1">
        {name} <span className="text-ink-500">(has {have})</span>
      </span>
      <span className="tabular-nums">{price(each, currency, curs)} each</span>
      {have > 1 && <input className="input w-16" type="number" min={1} max={have} aria-label={`How many ${name} to sell`} value={qty} onChange={(e) => setQty(Math.max(1, Math.min(have, +e.target.value)))} />}
      <button
        className="btn"
        disabled={go.isPending}
        onClick={() => window.confirm(`Sell ${qty} × ${name} for ${price(each * qty, currency, curs)}?`) && go.mutate(undefined, { onSuccess: () => (renew(), setQty(1)) })}
      >
        Sell
      </button>
      <ErrorText error={go.error} />
    </li>
  );
}

function ShopForm({ cid, shop, onDone }: { cid: string; shop?: Shop; onDone: () => void }) {
  const [f, setF] = useState({
    name: shop?.name ?? "",
    keeper: shop?.keeper ?? "",
    hub_id: shop?.hub_id ?? null,
    description: shop?.description ?? "",
    visible: shop?.visible ?? true,
    is_open: shop?.is_open ?? true,
    buys_items: shop?.buys_items ?? true,
    sell_rate: shop?.sell_rate ?? 50,
    faction_id: shop?.faction_id ?? null,
  });
  const factions = useFactions(cid).data ?? [];
  const hubs = useHubs(cid).data ?? [];
  const inv = [["shops", cid]];
  const save = useAction(() => (shop ? api.patch(`/shops/${shop.id}`, f) : api.post(`/campaigns/${cid}/shops`, f)), inv);
  const del = useAction(() => api.del(`/shops/${shop!.id}`), inv);
  return (
    <div className="card space-y-2 text-sm">
      <div className="flex flex-wrap gap-2">
        <input className="input min-w-48 flex-1" placeholder="Shop name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input className="input w-48" placeholder="Keeper (optional)" value={f.keeper} onChange={(e) => setF({ ...f, keeper: e.target.value })} />
        {hubs.length > 0 && (
          <select className="input w-48" aria-label="Hub town" value={f.hub_id ?? ""} onChange={(e) => setF({ ...f, hub_id: e.target.value || null })}>
            <option value="">Not in a hub</option>
            {hubs.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
                {h.discovered ? "" : " (undiscovered)"}
              </option>
            ))}
          </select>
        )}
      </div>
      <textarea className="input h-16 w-full" placeholder="Description" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={f.is_open} onChange={(e) => setF({ ...f, is_open: e.target.checked })} /> Open
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={f.visible} onChange={(e) => setF({ ...f, visible: e.target.checked })} /> Players can see it
          {f.hub_id && <span className="text-xs text-ink-500">(once its hub is discovered)</span>}
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={f.buys_items} onChange={(e) => setF({ ...f, buys_items: e.target.checked })} /> Buys items at
        </label>
        <input className="input w-16" type="number" min={0} max={100} aria-label="Buy-back percentage" value={f.sell_rate} disabled={!f.buys_items} onChange={(e) => setF({ ...f, sell_rate: +e.target.value })} />%
        {factions.length > 0 && (
          <label className="flex items-center gap-1">
            Prices follow standing with
            <select className="input" value={f.faction_id ?? ""} onChange={(e) => setF({ ...f, faction_id: e.target.value || null })}>
              <option value="">no one</option>
              {factions.map((x) => (
                <option key={x.id} value={x.id}>
                  {x.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-primary" disabled={!f.name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          {shop ? "Save shop" : "Add shop"}
        </button>
        {shop && (
          <button className="btn btn-danger" onClick={() => window.confirm(`Delete ${shop.name}? Past purchases stay in the history.`) && del.mutate(undefined, { onSuccess: onDone })}>
            Delete shop
          </button>
        )}
      </div>
      <ErrorText error={save.error ?? del.error} />
    </div>
  );
}

function AddStock({ c, s }: { c: Campaign; s: Shop }) {
  const items = (useItems(c.id).data ?? []).filter((i) => !s.stock.some((l) => l.item.id === i.id));
  const [itemId, setItem] = useState("");
  const [p, setP] = useState<string>("");
  const [left, setLeft] = useState<string>("");
  const add = useAction(
    () => api.post(`/shops/${s.id}/stock`, { item_id: itemId, price: p === "" ? null : +p, stock: left === "" ? null : +left }),
    [["shops", c.id]],
  );
  const chosen = items.find((i) => i.id === itemId);
  return (
    <div className="flex flex-wrap items-center gap-2 rounded bg-parchment-100 p-2">
      <select className="input w-56" value={itemId} aria-label="Item to sell" onChange={(e) => setItem(e.target.value)}>
        <option value="">Stock an item…</option>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.name}
          </option>
        ))}
      </select>
      <input className="input w-28" type="number" min={0} placeholder={chosen ? `${chosen.value} (listed)` : "Price"} aria-label="Price" value={p} onChange={(e) => setP(e.target.value)} />
      <input className="input w-28" type="number" min={0} placeholder="Stock: ∞" aria-label="How many in stock" value={left} onChange={(e) => setLeft(e.target.value)} />
      <button className="btn" disabled={!itemId || add.isPending} onClick={() => add.mutate(undefined, { onSuccess: () => (setItem(""), setP(""), setLeft("")) })}>
        Add to shelves
      </button>
      <ErrorText error={add.error} />
    </div>
  );
}
