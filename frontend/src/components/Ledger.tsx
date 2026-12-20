import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction, useAdventureRewards, useCharacters, useCurrencies, useLedger } from "../lib/queries";
import type { Adventure, Campaign, Character, Currency, LedgerEntry } from "../lib/types";
import { Empty, ErrorText } from "./ui";

const label = (key: string, curs: Currency[] = []) => (key === "xp" ? "XP" : (curs.find((c) => c.key === key)?.name ?? key));

/** Milestone levels only matter (and only show) in milestone campaigns. */
const shownCurrencies = (curs: Currency[], campaign: Campaign) =>
  curs.filter((c) => c.key !== "lvl" || campaign.progression === "milestone");

export const fmt = (n: number, signed = false) => (signed && n > 0 ? "+" : "") + n.toLocaleString();

const KIND: Record<LedgerEntry["kind"], string> = {
  reward: "Reward",
  manual: "Adjustment",
  correction: "Correction",
  transfer: "Transfer",
  reset: "Reset",
  purchase: "Purchase",
  sale: "Sale",
  trade: "Trade",
  loot: "Loot",
  downtime: "Downtime",
};

/** Balances, history, transfers and DM adjustments for one character. Owner and DMs only. */
export function LedgerPanel({ campaign, ch, isDm, isOwner }: { campaign: Campaign; ch: Character; isDm: boolean; isOwner: boolean }) {
  const curs = shownCurrencies(useCurrencies(campaign.id).data ?? [], campaign);
  const ledger = useLedger(ch.id);
  const [showAll, setShowAll] = useState(false);
  if (!ledger.data) return null;
  const { balances, entries } = ledger.data;
  const shown = showAll ? entries : entries.slice(0, 10);
  const active = ch.status === "active";

  return (
    <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Purse and experience</h2>
      <dl className="flex flex-wrap gap-2">
        {curs.map((c) => (
          <div key={c.key} className="rounded bg-parchment-200 px-3 py-1">
            <dt className="text-xs text-ink-500">{label(c.key, curs)}</dt>
            <dd className="font-semibold tabular-nums">{fmt(balances[c.key] ?? 0)}</dd>
          </div>
        ))}
      </dl>
      {entries.length === 0 ? (
        <p className="text-sm text-ink-500">No rewards or spending yet. Starting XP and gold are included above.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-500 uppercase">
              <tr>
                <th className="py-1 pr-2">When</th>
                <th className="pr-2 text-right">Amount</th>
                <th className="pr-2">What</th>
                <th className="pr-2">By</th>
                {isDm && <th />}
              </tr>
            </thead>
            <tbody className="divide-y divide-ink-700/10">
              {shown.map((e) => (
                <EntryRow key={e.id} e={e} curs={curs} campaign={campaign} canCorrect={isDm && !e.economy && !["transfer", "correction"].includes(e.kind) && !e.corrected} />
              ))}
            </tbody>
          </table>
          {entries.length > 10 && (
            <button className="mt-1 text-sm text-moss-700 underline" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Show fewer" : `Show all ${entries.length}`}
            </button>
          )}
        </div>
      )}
      {active && (isOwner || isDm) && <TransferForm campaign={campaign} ch={ch} curs={curs} />}
      {isDm && <AdjustForm ch={ch} curs={curs} />}
    </section>
  );
}

function EntryRow({ e, curs, campaign, canCorrect }: { e: LedgerEntry; curs: Currency[]; campaign: Campaign; canCorrect: boolean }) {
  const [fixing, setFixing] = useState(false);
  const [amount, setAmount] = useState(e.amount);
  const [reason, setReason] = useState("");
  const fix = useAction(() => api.post(`/ledger/${e.id}/correct`, { new_amount: amount, reason }), [["characters"]]);
  return (
    <>
      <tr className={e.corrected ? "text-ink-500 line-through" : ""}>
        <td className="py-1 pr-2 whitespace-nowrap">{new Date(e.created_at).toLocaleDateString()}</td>
        <td className={`pr-2 text-right tabular-nums ${e.amount < 0 ? "text-blood-600" : "text-moss-700"}`}>
          {fmt(e.amount, true)} {label(e.currency, curs)}
        </td>
        <td className="pr-2">
          <span className="text-xs text-ink-500">{KIND[e.kind]} · </span>
          {e.adventure_id ? (
            <Link className="underline" to={`/c/${campaign.id}/adventures/${e.adventure_id}`}>
              {e.reason}
            </Link>
          ) : (
            e.reason
          )}
        </td>
        <td className="pr-2 text-ink-500">{e.author_name ?? "Marches"}</td>
        {canCorrect && (
          <td>
            <button className="text-xs text-ink-500 underline" onClick={() => setFixing(!fixing)}>
              Correct
            </button>
          </td>
        )}
      </tr>
      {fixing && (
        <tr>
          <td colSpan={5} className="space-y-1 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <label className="text-sm">
                Should have been <input className="input w-28" type="number" value={amount} onChange={(x) => setAmount(+x.target.value)} />
              </label>
              <input className="input flex-1" placeholder="Why (shown in the history)" value={reason} onChange={(x) => setReason(x.target.value)} />
              <button className="btn" disabled={!reason.trim() || fix.isPending} onClick={() => fix.mutate(undefined, { onSuccess: () => setFixing(false) })}>
                Save correction
              </button>
            </div>
            <p className="text-xs text-ink-500">The original stays in the history. Marches adds a reversing entry and, if not 0, the right amount.</p>
            <ErrorText error={fix.error} />
          </td>
        </tr>
      )}
    </>
  );
}

function TransferForm({ campaign, ch, curs }: { campaign: Campaign; ch: Character; curs: Currency[] }) {
  const others = (useCharacters(campaign.id, { status: "active" }).data ?? []).filter((c) => c.id !== ch.id);
  const movable = curs.filter((c) => c.transferable && c.key !== "xp");
  const [to, setTo] = useState("");
  const [currency, setCurrency] = useState("gp");
  const [amount, setAmount] = useState(0);
  const [note, setNote] = useState("");
  const send = useAction(
    () => api.post(`/characters/${ch.id}/transfer`, { to_character_id: to, currency, amount, note }),
    [["characters"]],
  );
  if (movable.length === 0 || others.length === 0) return null;
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-medium">Give to another character</summary>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input className="input w-24" type="number" min={1} value={amount || ""} placeholder="Amount" onChange={(e) => setAmount(+e.target.value)} />
        <select className="input w-32" value={currency} onChange={(e) => setCurrency(e.target.value)}>
          {movable.map((c) => (
            <option key={c.key} value={c.key}>
              {c.name}
            </option>
          ))}
        </select>
        <span>to</span>
        <select className="input w-44" value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">Choose…</option>
          {others.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
              {c.owner_name ? ` (${c.owner_name})` : ""}
            </option>
          ))}
        </select>
        <input className="input flex-1" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button
          className="btn"
          disabled={!to || amount <= 0 || send.isPending}
          onClick={() => send.mutate(undefined, { onSuccess: () => (setAmount(0), setNote("")) })}
        >
          Send
        </button>
      </div>
      <ErrorText error={send.error} />
    </details>
  );
}

function AdjustForm({ ch, curs }: { ch: Character; curs: Currency[] }) {
  const [currency, setCurrency] = useState("gp");
  const [amount, setAmount] = useState(0);
  const [reason, setReason] = useState("");
  const add = useAction(() => api.post(`/characters/${ch.id}/ledger`, { currency, amount, reason }), [["characters"]]);
  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-medium">DM: add or remove</summary>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input className="input w-28" type="number" value={amount || ""} placeholder="±Amount" onChange={(e) => setAmount(+e.target.value)} />
        <select className="input w-32" value={currency} onChange={(e) => setCurrency(e.target.value)}>
          {curs.map((c) => (
            <option key={c.key} value={c.key}>
              {label(c.key, curs)}
            </option>
          ))}
        </select>
        <input className="input flex-1" placeholder="Reason, e.g. bought plate armour" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button
          className="btn"
          disabled={!amount || !reason.trim() || add.isPending}
          onClick={() => add.mutate(undefined, { onSuccess: () => (setAmount(0), setReason("")) })}
        >
          Record
        </button>
      </div>
      <ErrorText error={add.error} />
    </details>
  );
}

/** Hand out XP and currency to everyone who attended a completed adventure. */
export function RewardsPanel({ a, campaign }: { a: Adventure; campaign: Campaign }) {
  const curs = shownCurrencies(useCurrencies(campaign.id).data ?? [], campaign);
  const given = useAdventureRewards(a.id).data ?? [];
  const attended = (a.signups ?? []).filter((s) => s.status === "attended");
  const [everyone, setEveryone] = useState<Record<string, number>>({});
  const [extra, setExtra] = useState<Record<string, Record<string, number>>>({});
  const [reason, setReason] = useState("");
  const give = useAction(
    () => api.post(`/adventures/${a.id}/rewards`, { everyone, per_character: extra, reason }),
    [["characters"], ["notifications"]],
  );
  const setX = (charId: string, key: string, v: number) => setExtra({ ...extra, [charId]: { ...extra[charId], [key]: v } });
  const anything = Object.values(everyone).some(Boolean) || Object.values(extra).some((m) => Object.values(m).some(Boolean));

  return (
    <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Rewards</h2>
      {attended.length === 0 ? (
        <Empty>Nobody is marked as attended, so there's no one to reward.</Empty>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="text-sm">
              <thead className="text-left text-xs text-ink-500 uppercase">
                <tr>
                  <th className="pr-3" />
                  {curs.map((c) => (
                    <th key={c.key} className="pr-2">
                      {label(c.key, curs)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="py-1 pr-3 font-medium">Everyone</td>
                  {curs.map((c) => (
                    <td key={c.key} className="pr-2">
                      <input
                        className="input w-24"
                        type="number"
                        aria-label={`${c.name} for everyone`}
                        value={everyone[c.key] || ""}
                        onChange={(e) => setEveryone({ ...everyone, [c.key]: +e.target.value })}
                      />
                    </td>
                  ))}
                </tr>
                {attended.map((s) => (
                  <tr key={s.id}>
                    <td className="py-1 pr-3">
                      <span className="text-ink-500">+</span> {s.character_name}
                    </td>
                    {curs.map((c) => (
                      <td key={c.key} className="pr-2">
                        <input
                          className="input w-24"
                          type="number"
                          aria-label={`Extra ${c.name} for ${s.character_name}`}
                          value={extra[s.character_id]?.[c.key] || ""}
                          onChange={(e) => setX(s.character_id, c.key, +e.target.value)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-ink-500">Rows under Everyone are extras on top, for a find or a heroic moment.</p>
          <div className="flex flex-wrap gap-2">
            <input className="input flex-1" placeholder={`Reason (default: Rewards: ${a.title})`} value={reason} onChange={(e) => setReason(e.target.value)} />
            <button
              className="btn btn-primary"
              disabled={!anything || give.isPending}
              onClick={() => give.mutate(undefined, { onSuccess: () => (setEveryone({}), setExtra({}), setReason("")) })}
            >
              Hand out rewards
            </button>
          </div>
          <ErrorText error={give.error} />
        </>
      )}
      {given.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">Already handed out</h3>
          <ul className="text-sm">
            {given.map((e) => (
              <li key={e.id} className={e.corrected ? "text-ink-500 line-through" : ""}>
                {e.character_name}: {fmt(e.amount, true)} {label(e.currency, curs)} <span className="text-ink-500">· {e.reason}</span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-ink-500">To fix a mistake, use Correct in the character's history.</p>
        </div>
      )}
    </section>
  );
}

/** Admin: custom currencies (downtime days, renown…) and their scheduled resets. */
export function CurrencyEditor({ cid }: { cid: string }) {
  const curs = useCurrencies(cid).data ?? [];
  const inv = [["currencies", cid], ["characters"]];
  const [n, setN] = useState({ name: "", transferable: true, reset_period: "none" as Currency["reset_period"], reset_to: 0 });
  const add = useAction(
    () =>
      api.post(`/campaigns/${cid}/currencies`, {
        ...n,
        key: n.name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 20) || "currency",
        position: curs.length + 1,
      }),
    inv,
  );
  const patch = useAction(({ id, body }: { id: string; body: Partial<Currency> }) => api.patch(`/currencies/${id}`, body), inv, {
    concurrent: true,
  });
  const del = useAction((id: string) => api.del(`/currencies/${id}`), inv);
  const reset = useAction((id: string) => api.post(`/currencies/${id}/reset`), inv);

  return (
    <section className="card space-y-2">
      <h2 className="text-lg font-semibold">Currencies</h2>
      <p className="text-sm text-ink-500">
        XP and gold are built in. Add others such as downtime days or renown. A weekly or monthly reset sets every active character back to
        the same amount (in the campaign's time zone).
      </p>
      <ul className="divide-y divide-ink-700/10 text-sm">
        {curs.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center gap-2 py-1">
            <span className="flex-1 font-medium">{label(c.key, curs)}</span>
            {c.key !== "xp" && (
              <>
                <label className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={c.transferable}
                    onChange={(e) => patch.mutate({ id: c.id, body: { transferable: e.target.checked } })}
                  />
                  Can be given
                </label>
                <select
                  className="input w-28"
                  value={c.reset_period}
                  aria-label={`${c.name} reset`}
                  onChange={(e) => patch.mutate({ id: c.id, body: { reset_period: e.target.value as Currency["reset_period"] } })}
                >
                  <option value="none">No reset</option>
                  <option value="weekly">Weekly</option>
                  <option value="monthly">Monthly</option>
                </select>
                {c.reset_period !== "none" && <span className="text-ink-500">to {c.reset_to}</span>}
                {c.reset_period !== "none" && (
                  <button className="text-xs underline" onClick={() => window.confirm(`Reset everyone's ${c.name} to ${c.reset_to} now?`) && reset.mutate(c.id)}>
                    Reset now
                  </button>
                )}
              </>
            )}
            {!c.system && (
              <button className="text-blood-600" onClick={() => window.confirm(`Remove ${c.name}?`) && del.mutate(c.id)} aria-label={`Remove ${c.name}`}>
                ✕
              </button>
            )}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input className="input w-44" placeholder="Name, e.g. Downtime days" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} />
        <select className="input w-28" value={n.reset_period} onChange={(e) => setN({ ...n, reset_period: e.target.value as Currency["reset_period"] })}>
          <option value="none">No reset</option>
          <option value="weekly">Weekly</option>
          <option value="monthly">Monthly</option>
        </select>
        {n.reset_period !== "none" && (
          <label>
            to <input className="input w-20" type="number" min={0} value={n.reset_to} onChange={(e) => setN({ ...n, reset_to: +e.target.value })} />
          </label>
        )}
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={n.transferable} onChange={(e) => setN({ ...n, transferable: e.target.checked })} /> Can be given
        </label>
        <button className="btn" disabled={!n.name.trim() || add.isPending} onClick={() => add.mutate(undefined, { onSuccess: () => setN({ ...n, name: "" }) })}>
          Add currency
        </button>
      </div>
      <ErrorText error={add.error ?? patch.error ?? del.error ?? reset.error} />
    </section>
  );
}
