import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { Empty, ErrorText, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useCharacters } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Adventure, Campaign, CharacterReputation, Faction, FactionRank } from "../lib/types";

export const useFactions = (cid: string) =>
  useQuery({ queryKey: ["factions", cid], queryFn: () => api.get<Faction[]>(`/campaigns/${cid}/factions`) });

const DEFAULT_RANKS: FactionRank[] = [
  { name: "Hostile", min: -50, price_percent: 150 },
  { name: "Unfriendly", min: -10, price_percent: 115 },
  { name: "Neutral", min: 0, price_percent: 100 },
  { name: "Friendly", min: 10, price_percent: 95 },
  { name: "Honoured", min: 25, price_percent: 90 },
  { name: "Exalted", min: 50, price_percent: 80 },
];

/** Where a score sits between the faction's lowest and highest rank, measured from zero. */
function StandingBar({ score, ranks }: { score: number; ranks: FactionRank[] }) {
  const lo = Math.min(0, score, ...ranks.map((r) => r.min));
  const hi = Math.max(1, score, ...ranks.map((r) => r.min));
  const at = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const [from, to] = score < 0 ? [at(score), at(0)] : [at(0), at(score)];
  return (
    <span aria-hidden className="relative block h-2.5 rounded-full bg-parchment-200">
      {ranks.map((r) => (
        <span key={r.name + r.min} className="absolute inset-y-0 w-px bg-ink-700/25" style={{ left: `${at(r.min)}%` }} />
      ))}
      <span className={`absolute inset-y-0 rounded-full ${score < 0 ? "bg-blood-600" : "bg-moss-600"}`} style={{ left: `${from}%`, width: `max(4px, ${to - from}%)` }} />
    </span>
  );
}

function FactionForm({ c, f, onDone }: { c: Campaign; f?: Faction; onDone: () => void }) {
  const [d, setD] = useState({ name: f?.name ?? "", summary: f?.summary ?? "", visible: f?.visible ?? true, ranks: f?.ranks ?? DEFAULT_RANKS });
  const inv = [["factions", c.id], ["adventures"]];
  const save = useAction(() => (f ? api.patch(`/factions/${f.id}`, d) : api.post(`/campaigns/${c.id}/factions`, d)), inv);
  const del = useAction(() => api.del(`/factions/${f!.id}`), inv);
  const setRank = (i: number, r: Partial<FactionRank>) => setD({ ...d, ranks: d.ranks.map((x, j) => (j === i ? { ...x, ...r } : x)) });
  return (
    <section className="card space-y-2 text-sm">
      <input className="input w-full" placeholder="Faction name" value={d.name} maxLength={120} onChange={(e) => setD({ ...d, name: e.target.value })} />
      <textarea className="input w-full" rows={2} placeholder="Who they are (players see this)" value={d.summary} onChange={(e) => setD({ ...d, summary: e.target.value })} />
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={d.visible} onChange={(e) => setD({ ...d, visible: e.target.checked })} /> Players know about this faction
      </label>
      <div>
        <div className="text-xs font-semibold text-ink-500 uppercase">Ranks: name, standing it starts at, shop prices</div>
        <ul className="mt-1 space-y-1">
          {d.ranks.map((r, i) => (
            <li key={i} className="flex flex-wrap items-center gap-1">
              <input className="input w-40" value={r.name} maxLength={40} onChange={(e) => setRank(i, { name: e.target.value })} />
              <span>from</span>
              <input className="input w-20" type="number" value={r.min} onChange={(e) => setRank(i, { min: +e.target.value })} />
              <span>prices</span>
              <input className="input w-20" type="number" min={10} max={500} value={r.price_percent} onChange={(e) => setRank(i, { price_percent: +e.target.value })} />
              <span>%</span>
              <button className="btn px-2" aria-label="Remove rank" disabled={d.ranks.length === 1} onClick={() => setD({ ...d, ranks: d.ranks.filter((_, j) => j !== i) })}>
                ✕
              </button>
            </li>
          ))}
        </ul>
        <button className="btn mt-1" onClick={() => setD({ ...d, ranks: [...d.ranks, { name: "New rank", min: (d.ranks.at(-1)?.min ?? 0) + 10, price_percent: 100 }] })}>
          Add a rank
        </button>
      </div>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!d.name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          {f ? "Save faction" : "Add faction"}
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
        {f && (
          <button
            className="btn btn-danger ml-auto"
            onClick={() => window.confirm(`Delete ${f.name} and every standing with it?`) && del.mutate(undefined, { onSuccess: onDone })}
          >
            Delete
          </button>
        )}
      </div>
      <ErrorText error={save.error ?? del.error} />
    </section>
  );
}

/** DM form: raise or lower standing for some characters, or everyone who went on an adventure. */
export function ReputationChange({ c, factions, adventure }: { c: Campaign; factions: Faction[]; adventure?: Adventure }) {
  const chars = (useCharacters(c.id).data ?? []).filter((x) => x.status === "active");
  const [fid, setFid] = useState(factions[0]?.id ?? "");
  const [amount, setAmount] = useState(5);
  const [reason, setReason] = useState("");
  const [who, setWho] = useState<Set<string>>(new Set());
  const [done, setDone] = useState("");
  const send = useAction(
    () =>
      api.post(`/factions/${fid}/reputation`, {
        amount,
        reason,
        character_ids: [...who],
        adventure_id: adventure?.id ?? null,
      }),
    [["factions", c.id], ["reputation"]],
  );
  if (factions.length === 0) return null;
  return (
    <div className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <select className="input" value={fid} onChange={(e) => setFid(e.target.value)}>
          {factions.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
              {f.visible ? "" : " (hidden)"}
            </option>
          ))}
        </select>
        <input className="input w-20" type="number" value={amount} onChange={(e) => setAmount(+e.target.value)} aria-label="Change" />
        <input className="input min-w-48 flex-1" placeholder="Why" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
      </div>
      {!adventure && (
        <div className="flex flex-wrap gap-2">
          {chars.map((ch) => (
            <label key={ch.id} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={who.has(ch.id)}
                onChange={() => {
                  const n = new Set(who);
                  if (n.has(ch.id)) n.delete(ch.id);
                  else n.add(ch.id);
                  setWho(n);
                }}
              />
              {ch.name}
            </label>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2">
        <button
          className="btn btn-primary"
          disabled={!fid || !amount || !reason.trim() || (!adventure && who.size === 0) || send.isPending}
          onClick={() =>
            send.mutate(undefined, {
              onSuccess: () => {
                setDone(`${amount > 0 ? "+" : ""}${amount} recorded.`);
                setReason("");
                setWho(new Set());
              },
            })
          }
        >
          {adventure ? "Apply to everyone who attended" : "Record the change"}
        </button>
        {done && <span className="text-moss-700">{done}</span>}
      </div>
      <ErrorText error={send.error} />
    </div>
  );
}

export function AdventureReputationPanel({ c, a }: { c: Campaign; a: Adventure }) {
  const factions = useFactions(c.id).data ?? [];
  if (factions.length === 0) return null;
  return (
    <section className="card space-y-2">
      <h2 className="text-xl">Reputation from this session</h2>
      <ReputationChange c={c} factions={factions} adventure={a} />
    </section>
  );
}

export function CharacterReputationPanel({ chId }: { chId: string }) {
  const q = useQuery({ queryKey: ["reputation", chId], queryFn: () => api.get<CharacterReputation>(`/characters/${chId}/reputation`) });
  const [open, setOpen] = useState(false);
  if (!q.data || q.data.standings.length === 0) return null;
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="text-xl">Standing</h2>
      <ul className="flex flex-wrap gap-2">
        {q.data.standings.map((s) => (
          <li key={s.faction_id} className="badge badge-plain" title={`${s.score} · shop prices ${s.price_percent}%`}>
            {s.faction_name}: {s.rank} ({s.score > 0 ? "+" : ""}
            {s.score}){s.visible ? "" : " · hidden"}
          </li>
        ))}
      </ul>
      {q.data.history.length > 0 && (
        <button className="text-xs underline" onClick={() => setOpen(!open)}>
          {open ? "Hide history" : "Show history"}
        </button>
      )}
      {open && (
        <ul className="space-y-1 text-xs">
          {q.data.history.map((h) => (
            <li key={h.id}>
              {fmtDateTime(h.created_at)} · {h.faction_name} {h.amount > 0 ? "+" : ""}
              {h.amount}: {h.reason}
              {h.author_name && <span className="text-ink-500"> ({h.author_name})</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function FactionsPage() {
  const c = useOutletContext<Campaign>();
  const q = useFactions(c.id);
  const isDm = c.my_role !== "player";
  const [editing, setEditing] = useState<string | null>(null);
  const factions = q.data ?? [];
  return (
    <div className="page">
      <PageHeader
        icon="black-flag"
        title="Factions"
        actions={
          isDm &&
          editing === null && (
            <button className="btn btn-primary" onClick={() => setEditing("new")}>
              New faction
            </button>
          )
        }
      >
        {isDm
          ? "Guilds, temples and houses that remember what characters do. Standing can unlock adventures and change shop prices."
          : "Who in the world thinks what of your characters. Some adventures need a good name with a faction, and some shops charge by it."}
      </PageHeader>
      {editing === "new" && <FactionForm c={c} onDone={() => setEditing(null)} />}
      {q.isSuccess && factions.length === 0 && editing !== "new" && <Empty icon="black-flag">No factions yet.</Empty>}
      {factions.map((f) =>
        editing === f.id ? (
          <FactionForm key={f.id} c={c} f={f} onDone={() => setEditing(null)} />
        ) : (
          <section key={f.id} className="card space-y-2">
            <div className="flex flex-wrap items-baseline gap-2">
              <h2 className="text-2xl leading-tight">{f.name}</h2>
              {!f.visible && <span className="badge badge-secret">Hidden from players</span>}
              {f.wiki_page_id && (
                <Link className="text-sm underline" to={`/c/${c.id}/wiki/${f.wiki_page_id}`}>
                  Wiki page
                </Link>
              )}
              {isDm && (
                <button className="btn ml-auto" onClick={() => setEditing(f.id)}>
                  Edit
                </button>
              )}
            </div>
            {f.summary && <p className="text-sm whitespace-pre-wrap">{f.summary}</p>}
            {f.standings.length > 0 ? (
              <ul className="divide-y divide-ink-700/10 text-sm">
                {f.standings.map((s) => (
                  <li key={s.character_id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 py-2 sm:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_9rem]">
                    <span className="truncate">
                      <Link className="font-medium hover:underline" to={`/c/${c.id}/characters/${s.character_id}`}>
                        {s.character_name}
                      </Link>
                      {isDm && s.owner_name && <span className="text-ink-500"> ({s.owner_name})</span>}
                    </span>
                    <span className="order-last col-span-2 sm:order-none sm:col-span-1">
                      <StandingBar score={s.score} ranks={f.ranks} />
                    </span>
                    <span className="text-right">
                      <span className="font-medium">{s.rank}</span> <span className="text-ink-500 tabular-nums">{s.score > 0 ? `+${s.score}` : s.score}</span>
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink-500">No standings recorded yet.</p>
            )}
            <details className="text-xs text-ink-500">
              <summary className="cursor-pointer">Ranks</summary>
              {f.ranks.map((r) => `${r.name} from ${r.min}`).join(" · ")}
            </details>
          </section>
        ),
      )}
      {isDm && factions.length > 0 && (
        <section className="card space-y-2">
          <h2 className="text-xl">Change standing</h2>
          <ReputationChange c={c} factions={factions} />
        </section>
      )}
      <ErrorText error={q.error} />
    </div>
  );
}
