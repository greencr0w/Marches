import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useCharacters, useCurrencies, useInventory, useItems, useMe, useTrades } from "../lib/queries";
import type { Campaign, Currency, Trade, TradeBundle } from "../lib/types";
import { curLabel } from "./Inventory";
import { Empty, ErrorText } from "./ui";

const STATUS: Record<Trade["status"], [string, string]> = {
  pending: ["Waiting", "bg-warn-bg text-warn-text"],
  accepted: ["Done", "bg-moss-600 text-parchment-50"],
  declined: ["Declined", "bg-parchment-200 text-ink-500"],
  cancelled: ["Withdrawn", "bg-parchment-200 text-ink-500"],
};

const describe = (b: TradeBundle, curs: Currency[]) =>
  [...b.items.map((i) => (i.quantity === 1 ? i.item.name : `${i.quantity} × ${i.item.name}`)), ...Object.entries(b.currencies).map(([k, v]) => `${v.toLocaleString()} ${k === "gp" ? "gp" : curLabel(k, curs)}`)].join(", ") ||
  "nothing";

/** Offers between characters. Nothing moves until the other player accepts; DMs can reverse a done trade. */
export function Trades({ c, isDm }: { c: Campaign; isDm: boolean }) {
  const trades = useTrades(c.id).data ?? [];
  const curs = useCurrencies(c.id).data ?? [];
  const [offering, setOffering] = useState(false);
  const open = trades.filter((t) => t.status === "pending");
  const past = trades.filter((t) => t.status !== "pending");
  return (
    <section className="space-y-3">
      <div className="card flex flex-wrap items-center gap-2 text-sm">
        <p className="flex-1 text-ink-500">
          Offer items or coins to another character and say what you want back. Nothing changes hands until they accept.
          {isDm ? " You see every trade and can reverse a finished one from Activity." : ""}
        </p>
        <button className="btn btn-primary" onClick={() => setOffering(!offering)}>
          {offering ? "Close" : "New offer"}
        </button>
      </div>
      {offering && <OfferForm c={c} curs={curs} onDone={() => setOffering(false)} />}
      <div className="card space-y-2 text-sm">
        <h2 className="text-lg font-semibold">Open offers</h2>
        {open.length === 0 ? <Empty>No open offers.</Empty> : open.map((t) => <TradeRow key={t.id} t={t} curs={curs} />)}
      </div>
      {past.length > 0 && (
        <details className="card text-sm">
          <summary className="cursor-pointer font-semibold">Past trades ({past.length})</summary>
          <div className="mt-2 space-y-2">
            {past.map((t) => (
              <TradeRow key={t.id} t={t} curs={curs} />
            ))}
          </div>
        </details>
      )}
    </section>
  );
}

function TradeRow({ t, curs }: { t: Trade; curs: Currency[] }) {
  const inv = [["trades"], ["characters"], ["notifications"]];
  const act = useAction((what: "accept" | "decline" | "cancel") => api.post(`/trades/${t.id}/${what}`), inv);
  const [label, style] = STATUS[t.status];
  return (
    <div className="rounded border border-ink-700/10 p-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`badge ${style}`}>{t.reversed ? "Reversed by a DM" : label}</span>
        <span>
          <b>{t.from_character_name}</b> offers <b>{t.to_character_name}</b> {describe(t.give, curs)}
          {(t.get.items.length > 0 || Object.keys(t.get.currencies).length > 0) && <> for {describe(t.get, curs)}</>}
        </span>
        <span className="ml-auto text-xs text-ink-500">{new Date(t.created_at).toLocaleDateString()}</span>
      </div>
      {t.message && <p className="mt-1 text-ink-700 italic">“{t.message}”</p>}
      {(t.can_accept || t.can_cancel) && (
        <div className="mt-2 flex flex-wrap gap-2">
          {t.can_accept && (
            <>
              <button className="btn btn-primary" disabled={act.isPending} onClick={() => act.mutate("accept")}>
                Accept
              </button>
              <button className="btn" disabled={act.isPending} onClick={() => act.mutate("decline")}>
                Decline
              </button>
            </>
          )}
          {t.can_cancel && (
            <button className="btn" disabled={act.isPending} onClick={() => act.mutate("cancel")}>
              Withdraw
            </button>
          )}
        </div>
      )}
      <ErrorText error={act.error} />
    </div>
  );
}

type Side = { items: Record<string, number>; currencies: Record<string, number> };
const empty = (): Side => ({ items: {}, currencies: {} });
const toBody = (s: Side) => ({
  items: Object.entries(s.items)
    .filter(([, q]) => q > 0)
    .map(([item_id, quantity]) => ({ item_id, quantity })),
  currencies: Object.fromEntries(Object.entries(s.currencies).filter(([, v]) => v > 0)),
});

function OfferForm({ c, curs, onDone }: { c: Campaign; curs: Currency[]; onDone: () => void }) {
  const me = useMe().data!;
  const active = useCharacters(c.id, { status: "active" }).data ?? [];
  const mine = active.filter((x) => x.owner_id === me.id);
  const [fromId, setFrom] = useState("");
  const from = mine.find((x) => x.id === fromId) ?? mine[0];
  const [to, setTo] = useState("");
  const [give, setGive] = useState<Side>(empty);
  const [get, setGet] = useState<Side>(empty);
  const [message, setMessage] = useState("");
  const holdings = useInventory(from?.id ?? "", !!from).data?.holdings ?? [];
  const catalogue = useItems(c.id).data ?? [];
  const movable = curs.filter((x) => x.key !== "xp" && x.transferable);
  const send = useAction(
    () => api.post(`/characters/${from!.id}/trades`, { to_character_id: to, give: toBody(give), get: toBody(get), message }),
    [["trades"], ["notifications"]],
  );
  const any = [give, get].some((s) => Object.values(s.items).some((q) => q > 0) || Object.values(s.currencies).some((v) => v > 0));
  if (mine.length === 0) return <div className="card text-sm">You need an active character to trade.</div>;

  const side = (title: string, s: Side, set: (s: Side) => void, options: { id: string; name: string; max?: number }[], purse?: Record<string, number> | null) => (
    <fieldset className="flex-1 space-y-2 rounded bg-parchment-100 p-2">
      <legend className="font-semibold">{title}</legend>
      {options.length === 0 && <p className="text-ink-500">No items.</p>}
      {options.map((o) => (
        <label key={o.id} className="flex items-center gap-2">
          <input
            className="input w-16"
            type="number"
            min={0}
            max={o.max}
            value={s.items[o.id] || ""}
            placeholder="0"
            onChange={(e) => set({ ...s, items: { ...s.items, [o.id]: Math.max(0, Math.min(o.max ?? 1e5, +e.target.value)) } })}
          />
          <span className="flex-1">{o.name}</span>
          {o.max !== undefined && <span className="text-xs text-ink-500">has {o.max}</span>}
        </label>
      ))}
      <div className="flex flex-wrap gap-2">
        {movable.map((x) => (
          <label key={x.key} className="flex items-center gap-1">
            <input className="input w-24" type="number" min={0} placeholder="0" value={s.currencies[x.key] || ""} onChange={(e) => set({ ...s, currencies: { ...s.currencies, [x.key]: +e.target.value } })} />
            {curLabel(x.key, curs)}
            {purse && <span className="text-xs text-ink-500">(has {purse[x.key] ?? 0})</span>}
          </label>
        ))}
      </div>
    </fieldset>
  );

  return (
    <div className="card space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <select className="input w-48" aria-label="Trade as" value={from?.id ?? ""} onChange={(e) => (setFrom(e.target.value), setGive(empty()))}>
          {mine.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
        <span>offers</span>
        <select className="input w-56" aria-label="Trade with" value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">Choose a character…</option>
          {active
            .filter((x) => x.id !== from?.id)
            .map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
                {x.owner_name ? ` (${x.owner_name})` : ""}
              </option>
            ))}
        </select>
      </div>
      <div className="flex flex-col gap-3 md:flex-row">
        {side(
          "You give",
          give,
          setGive,
          holdings.map((h) => ({ id: h.item.id, name: h.item.name, max: h.quantity })),
          from?.balances,
        )}
        {side(
          "You ask for",
          get,
          setGet,
          catalogue.map((i) => ({ id: i.id, name: i.name })),
        )}
      </div>
      <input className="input w-full" placeholder="Message (optional)" value={message} onChange={(e) => setMessage(e.target.value)} />
      <button className="btn btn-primary" disabled={!to || !any || send.isPending} onClick={() => send.mutate(undefined, { onSuccess: onDone })}>
        Send offer
      </button>
      <ErrorText error={send.error} />
    </div>
  );
}
