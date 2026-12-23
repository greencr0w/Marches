import { GameIconSvg } from "../art/MapArt";
import { itemIcon } from "../art/uiIcons";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction, useCurrencies, useInventory, useItems, useRequestId } from "../lib/queries";
import type { Campaign, Character, Currency, Item, Txn } from "../lib/types";
import { fmt } from "./Ledger";
import { Empty, ErrorText } from "./ui";

export const curLabel = (key: string, curs: Currency[] = []) => (key === "xp" ? "XP" : (curs.find((c) => c.key === key)?.name ?? key));

export const price = (n: number, key: string, curs: Currency[] = []) => `${n.toLocaleString()} ${key === "gp" ? "gp" : curLabel(key, curs)}`;

const TXN: Record<Txn["kind"], string> = {
  grant: "Given by a DM",
  loot: "Loot",
  remove: "Taken away",
  use: "Used up",
  purchase: "Bought",
  sale: "Sold",
  trade: "Trade",
  downtime: "Downtime",
  reversal: "Reversal",
};

const RARITY_INK: Record<string, string> = {
  uncommon: "text-moss-700",
  rare: "text-moss-700",
  "very rare": "text-blood-600",
  legendary: "text-blood-600",
  artifact: "text-blood-600",
};

/** What kind of thing it is, at a glance; the finer the item, the stronger the ink. */
export function ItemIcon({ item }: { item: Pick<Item, "category" | "rarity"> }) {
  return (
    <span aria-hidden className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-parchment-200 ${RARITY_INK[item.rarity] ?? "text-ink-700"}`}>
      <GameIconSvg name={itemIcon(item.category)} className="h-5 w-5" />
    </span>
  );
}

export function ItemBadges({ item }: { item: Item }) {
  return (
    <>
      {item.rarity && item.rarity !== "common" && <span className="badge badge-plain">{item.rarity}</span>}
      {item.attunement && <span className="badge badge-plain">Attunement</span>}
      {item.dm_only && <span className="badge badge-secret">Hidden</span>}
    </>
  );
}

/** What a character carries, with use/discard for the owner and hand-outs for DMs. Owner and DMs only. */
export function InventoryPanel({ campaign, ch, isDm, isOwner }: { campaign: Campaign; ch: Character; isDm: boolean; isOwner: boolean }) {
  const curs = useCurrencies(campaign.id).data ?? [];
  const inv = useInventory(ch.id);
  const [open, setOpen] = useState<string | null>(null);
  if (!inv.data) return null;
  const active = ch.status === "active";
  const mine = isOwner || isDm;
  if (!mine && inv.data.holdings.length === 0) return null;

  return (
    <section className="card space-y-3">
      <h2 className="text-xl">Inventory</h2>
      {inv.data.holdings.length === 0 ? (
        <p className="text-sm text-ink-500">Nothing yet. Items come from DMs, loot, shops and trades.</p>
      ) : (
        <ul className="divide-y divide-ink-700/10 text-sm">
          {inv.data.holdings.map(({ item, quantity }) => (
            <li key={item.id} className="py-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <ItemIcon item={item} />
                <button className="text-left font-medium hover:underline" onClick={() => setOpen(open === item.id ? null : item.id)} aria-expanded={open === item.id}>
                  {item.name}
                </button>
                {quantity !== 1 && <span className="tabular-nums text-ink-500">× {quantity}</span>}
                <ItemBadges item={item} />
                <span className="ml-auto text-xs text-ink-500">{item.category}</span>
              </div>
              {open === item.id && (
                <div className="mt-1 space-y-2 rounded bg-parchment-100 p-2">
                  {item.description && <p className="whitespace-pre-line">{item.description}</p>}
                  {item.value > 0 && <p className="text-xs text-ink-500">Listed value {price(item.value, item.value_currency, curs)}</p>}
                  {((isOwner && active) || isDm) && <RemoveForm ch={ch} item={item} max={quantity} isDm={isDm} />}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {isDm && <GrantForm campaign={campaign} ch={ch} />}
      {inv.data.history.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">History</summary>
          <TxnList txns={inv.data.history} curs={curs} campaign={campaign} canReverse={isDm} />
        </details>
      )}
    </section>
  );
}

function RemoveForm({ ch, item, max, isDm }: { ch: Character; item: Item; max: number; isDm: boolean }) {
  const [qty, setQty] = useState(1);
  const [reason, setReason] = useState("");
  const [rid, renew] = useRequestId();
  const go = useAction(
    (how: "used" | "discarded" | "removed") =>
      api.post(`/characters/${ch.id}/inventory/remove`, { item_id: item.id, quantity: qty, how, reason, request_id: rid }),
    [["characters"]],
  );
  const run = (how: "used" | "discarded" | "removed") => go.mutate(how, { onSuccess: () => (renew(), setReason(""), setQty(1)) });
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        {max > 1 && <input className="input w-20" type="number" min={1} max={max} value={qty} aria-label="How many" onChange={(e) => setQty(Math.max(1, Math.min(max, +e.target.value)))} />}
        <input className="input min-w-40 flex-1" placeholder={isDm ? "Note (needed to take away)" : "Note (optional)"} value={reason} onChange={(e) => setReason(e.target.value)} />
        <button className="btn" disabled={go.isPending} onClick={() => run("used")}>
          {item.consumable ? "Use" : "Used up"}
        </button>
        <button className="btn" disabled={go.isPending} onClick={() => window.confirm(`Throw away ${qty} × ${item.name}?`) && run("discarded")}>
          Discard
        </button>
        {isDm && (
          <button className="btn" disabled={go.isPending || !reason.trim()} onClick={() => run("removed")}>
            DM: take away
          </button>
        )}
      </div>
      <ErrorText error={go.error} />
    </div>
  );
}

type Line = { item_id: string; quantity: number };

/** DM: give a character items and/or coins. Also used to hand out a loot-table roll. */
export function GrantForm({
  campaign,
  ch,
  initial,
  adventureId,
  loot = false,
  onDone,
  open = false,
}: {
  campaign: Campaign;
  ch?: Character;
  initial?: { items: Line[]; currencies: Record<string, number> };
  adventureId?: string;
  loot?: boolean;
  onDone?: () => void;
  open?: boolean;
}) {
  const items = useItems(campaign.id).data ?? [];
  const curs = (useCurrencies(campaign.id).data ?? []).filter((c) => c.key !== "xp");
  const [lines, setLines] = useState<Line[]>(initial?.items ?? []);
  const [coins, setCoins] = useState<Record<string, number>>(initial?.currencies ?? {});
  const [reason, setReason] = useState(loot ? "Loot" : "");
  const [pick, setPick] = useState("");
  const [rid, renew] = useRequestId();
  const give = useAction(
    () =>
      api.post(`/characters/${ch!.id}/inventory/grant`, {
        items: lines.filter((l) => l.quantity > 0),
        currencies: Object.fromEntries(Object.entries(coins).filter(([, v]) => v > 0)),
        reason,
        loot,
        adventure_id: adventureId,
        request_id: rid,
      }),
    [["characters"], ["notifications"]],
  );
  const name = (id: string) => items.find((i) => i.id === id)?.name ?? "Unknown item";
  const any = lines.some((l) => l.quantity > 0) || Object.values(coins).some((v) => v > 0);

  const body = (
    <div className="mt-2 space-y-2">
      {lines.map((l, n) => (
        <div key={n} className="flex items-center gap-2">
          <input
            className="input w-20"
            type="number"
            min={1}
            value={l.quantity || ""}
            aria-label={`How many ${name(l.item_id)}`}
            onChange={(e) => setLines(lines.map((x, i) => (i === n ? { ...x, quantity: +e.target.value } : x)))}
          />
          <span className="flex-1">{name(l.item_id)}</span>
          <button className="text-blood-600" aria-label={`Remove ${name(l.item_id)}`} onClick={() => setLines(lines.filter((_, i) => i !== n))}>
            ✕
          </button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <select className="input w-56" value={pick} aria-label="Add an item" onChange={(e) => setPick(e.target.value)}>
          <option value="">Add an item…</option>
          {items.map((i) => (
            <option key={i.id} value={i.id}>
              {i.name}
            </option>
          ))}
        </select>
        <button className="btn" disabled={!pick} onClick={() => (setLines([...lines, { item_id: pick, quantity: 1 }]), setPick(""))}>
          Add
        </button>
        {items.length === 0 && (
          <Link className="text-xs underline" to={`/c/${campaign.id}/market`}>
            Create items in the catalogue first
          </Link>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {curs.map((c) => (
          <label key={c.key} className="flex items-center gap-1">
            <input className="input w-24" type="number" min={0} value={coins[c.key] || ""} onChange={(e) => setCoins({ ...coins, [c.key]: +e.target.value })} />
            {curLabel(c.key, curs)}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <input className="input flex-1" placeholder="Reason, shown in the history" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button
          className="btn btn-primary"
          disabled={!ch || !any || !reason.trim() || give.isPending}
          onClick={() => give.mutate(undefined, { onSuccess: () => (renew(), setLines([]), setCoins({}), onDone?.()) })}
        >
          Give{ch ? ` to ${ch.name}` : ""}
        </button>
      </div>
      <ErrorText error={give.error} />
    </div>
  );
  if (open) return body;
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-medium">DM: give items or coins</summary>
      {body}
    </details>
  );
}

/** Economy history, newest first. DMs can reverse an entry, which keeps it and adds its opposite. */
export function TxnList({ txns, curs, campaign, canReverse, showWho }: { txns: Txn[]; curs: Currency[]; campaign: Campaign; canReverse: boolean; showWho?: (t: Txn) => string }) {
  if (txns.length === 0) return <Empty>Nothing yet.</Empty>;
  return (
    <ul className="divide-y divide-ink-700/10">
      {txns.map((t) => (
        <TxnRow key={t.id} t={t} curs={curs} campaign={campaign} canReverse={canReverse} who={showWho?.(t)} />
      ))}
    </ul>
  );
}

function TxnRow({ t, curs, campaign, canReverse, who }: { t: Txn; curs: Currency[]; campaign: Campaign; canReverse: boolean; who?: string }) {
  const [fixing, setFixing] = useState(false);
  const [reason, setReason] = useState("");
  const rev = useAction(() => api.post(`/economy/txns/${t.id}/reverse`, { reason }), [["characters"], ["shops"], ["trades"]]);
  return (
    <li className={`py-1.5 ${t.reversed ? "text-ink-500" : ""}`}>
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="text-xs whitespace-nowrap text-ink-500">{new Date(t.created_at).toLocaleDateString()}</span>
        <span className="text-xs text-ink-500">{TXN[t.kind]}</span>
        {who && <span className="font-medium">{who}</span>}
        <span className={t.reversed ? "line-through" : ""}>
          {t.adventure_id ? (
            <Link className="underline" to={`/c/${campaign.id}/adventures/${t.adventure_id}`}>
              {t.summary}
            </Link>
          ) : (
            t.summary
          )}
        </span>
        {Object.entries(t.money).map(([k, v]) => (
          <span key={k} className={`tabular-nums ${v < 0 ? "text-blood-600" : "text-moss-700"}`}>
            {fmt(v, true)} {curLabel(k, curs)}
          </span>
        ))}
        <span className="text-xs text-ink-500">{t.author_name ?? ""}</span>
        {canReverse && !t.reversed && t.kind !== "reversal" && (
          <button className="ml-auto text-xs text-ink-500 underline" onClick={() => setFixing(!fixing)}>
            Reverse
          </button>
        )}
      </div>
      {fixing && (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <input className="input flex-1" placeholder="Why (shown in the history)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="btn" disabled={!reason.trim() || rev.isPending} onClick={() => rev.mutate(undefined, { onSuccess: () => setFixing(false) })}>
            Reverse it
          </button>
          <p className="w-full text-xs text-ink-500">Items and coins go back where they came from. The original stays in the history.</p>
          <ErrorText error={rev.error} />
        </div>
      )}
    </li>
  );
}
