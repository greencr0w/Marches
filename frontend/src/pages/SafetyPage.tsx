import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { Empty, ErrorText, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign, MyLimits, PartySafety, SafetyReport, TableSafety } from "../lib/types";

export const useTableSafety = (cid: string) =>
  useQuery({ queryKey: ["safety", cid], queryFn: () => api.get<TableSafety>(`/campaigns/${cid}/safety`) });

const split = (s: string) => s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);

/** A comma-separated list with quick-pick chips. */
export function ListInput({
  value,
  onChange,
  suggestions = [],
  placeholder,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  suggestions?: string[];
  placeholder?: string;
}) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => setText(value.join(", ")), [value.join("|")]);
  const have = new Set(value.map((v) => v.toLowerCase()));
  const extra = suggestions.filter((s) => !have.has(s.toLowerCase()));
  return (
    <div className="space-y-1">
      <input
        className="input w-full"
        value={text}
        placeholder={placeholder}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => onChange(split(text))}
      />
      {extra.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {extra.map((s) => (
            <button key={s} type="button" className="badge badge-plain hover:bg-parchment-300" onClick={() => onChange([...value, s])}>
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function TableRules({ c }: { c: Campaign }) {
  const q = useTableSafety(c.id);
  const [f, setF] = useState<TableSafety | null>(null);
  const save = useAction((b: TableSafety) => api.put(`/campaigns/${c.id}/safety`, b), [["safety", c.id]]);
  const admin = c.my_role === "admin";
  if (!q.data) return <ErrorText error={q.error} />;
  const t = f ?? q.data;
  const lbl = "text-xs font-semibold text-ink-500 uppercase";
  if (!admin || f === null)
    return (
      <section className="card space-y-2">
        <div className="flex items-baseline gap-2">
          <h2 className="flex-1 font-semibold">How this table plays</h2>
          {admin && (
            <button className="btn" onClick={() => setF(q.data)}>
              Edit
            </button>
          )}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <div className={lbl}>Lines (never in the game)</div>
            <p className="text-sm">{t.lines.join(", ") || "None set yet."}</p>
          </div>
          <div>
            <div className={lbl}>Veils (off screen only)</div>
            <p className="text-sm">{t.veils.join(", ") || "None set yet."}</p>
          </div>
        </div>
        <div>
          <div className={lbl}>Pausing, skipping and checking in</div>
          <p className="text-sm whitespace-pre-wrap">{t.tools || "Not written yet."}</p>
        </div>
        {t.content_notes.length > 0 && (
          <div>
            <div className={lbl}>Content notes DMs use on adventures</div>
            <div className="mt-1 flex flex-wrap gap-1">
              {t.content_notes.map((n) => (
                <span key={n} className="badge badge-plain">
                  {n}
                </span>
              ))}
            </div>
          </div>
        )}
      </section>
    );
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="text-xl">How this table plays</h2>
      <label className="block space-y-1">
        <span className={lbl}>Lines: never in the game, for everyone</span>
        <ListInput value={t.lines} onChange={(lines) => setF({ ...t, lines })} placeholder="Harm to children, sexual violence" />
      </label>
      <label className="block space-y-1">
        <span className={lbl}>Veils: can happen, but off screen</span>
        <ListInput value={t.veils} onChange={(veils) => setF({ ...t, veils })} placeholder="Torture" />
      </label>
      <label className="block space-y-1">
        <span className={lbl}>How players pause, skip or check in</span>
        <textarea
          className="input w-full"
          rows={3}
          value={t.tools}
          onChange={(e) => setF({ ...t, tools: e.target.value })}
          placeholder="Type X in the game chat to skip a scene, no questions asked. The DM checks in at the break."
        />
      </label>
      <label className="block space-y-1">
        <span className={lbl}>Content notes DMs pick from</span>
        <ListInput
          value={t.content_notes}
          onChange={(content_notes) => setF({ ...t, content_notes })}
          suggestions={["Spiders", "Body horror", "Undead", "Gore", "Insects", "Drowning", "Fire", "Claustrophobia", "Mind control"]}
        />
      </label>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate(t, { onSuccess: () => setF(null) })}>
          Save
        </button>
        <button className="btn" onClick={() => setF(null)}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </section>
  );
}

function MyLimitsCard({ c }: { c: Campaign }) {
  const table = useTableSafety(c.id).data;
  const q = useQuery({ queryKey: ["my-safety", c.id], queryFn: () => api.get<MyLimits>(`/campaigns/${c.id}/my-safety`) });
  const [f, setF] = useState<MyLimits | null>(null);
  const [saved, setSaved] = useState(false);
  const save = useAction((b: MyLimits) => api.put(`/campaigns/${c.id}/my-safety`, b), [["my-safety", c.id], ["adventures"]]);
  if (!q.data) return <ErrorText error={q.error} />;
  const t = f ?? q.data;
  const lbl = "text-xs font-semibold text-ink-500 uppercase";
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="text-xl">My limits</h2>
      <p className="text-ink-700">
        Only you and this campaign's DMs see these. DMs see them when you sign up, and adventures whose content notes match
        one of your lines are marked for you (and can be hidden from your list).
      </p>
      <label className="block space-y-1">
        <span className={lbl}>My lines</span>
        <ListInput value={t.lines} onChange={(lines) => setF({ ...t, lines })} suggestions={table?.content_notes ?? []} />
      </label>
      <label className="block space-y-1">
        <span className={lbl}>My veils</span>
        <ListInput value={t.veils} onChange={(veils) => setF({ ...t, veils })} suggestions={table?.content_notes ?? []} />
      </label>
      <label className="block space-y-1">
        <span className={lbl}>Anything else the DM should know</span>
        <textarea className="input w-full" rows={2} maxLength={1000} value={t.note} onChange={(e) => setF({ ...t, note: e.target.value })} />
      </label>
      <div className="flex items-center gap-2">
        <button
          className="btn btn-primary"
          disabled={f === null || save.isPending}
          onClick={() =>
            save.mutate(t, {
              onSuccess: () => {
                setF(null);
                setSaved(true);
              },
            })
          }
        >
          Save my limits
        </button>
        {saved && f === null && <span className="text-moss-700">Saved.</span>}
      </div>
      <ErrorText error={save.error} />
    </section>
  );
}

function Concerns({ c }: { c: Campaign }) {
  const [params] = useSearchParams();
  const advId = params.get("adventure");
  const q = useQuery({ queryKey: ["safety-reports", c.id], queryFn: () => api.get<SafetyReport[]>(`/campaigns/${c.id}/safety-reports`) });
  const [text, setText] = useState("");
  const [anon, setAnon] = useState(true);
  const [sent, setSent] = useState(false);
  const send = useAction(
    () => api.post(`/campaigns/${c.id}/safety-reports`, { text, anonymous: anon, adventure_id: advId }),
    [["safety-reports", c.id]],
  );
  const admin = c.my_role === "admin";
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="text-xl">Raise a concern</h2>
      <p className="text-ink-700">
        Something at the table didn't sit right? Tell the campaign's admins. If you send it anonymously, Marches doesn't keep
        your name at all, so nobody can see who sent it (you won't be able to see it again either).
        {advId && " It will be linked to the adventure you came from."}
      </p>
      <textarea className="input w-full" rows={3} value={text} maxLength={5000} onChange={(e) => setText(e.target.value)} />
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={anon} onChange={(e) => setAnon(e.target.checked)} /> Send anonymously
      </label>
      <div className="flex items-center gap-2">
        <button
          className="btn btn-primary"
          disabled={text.trim().length < 3 || send.isPending}
          onClick={() =>
            send.mutate(undefined, {
              onSuccess: () => {
                setText("");
                setSent(true);
              },
            })
          }
        >
          Send to the admins
        </button>
        {sent && <span className="text-moss-700">Sent. Thank you.</span>}
      </div>
      <ErrorText error={send.error} />
      {(q.data?.length ?? 0) > 0 && <h3 className="pt-2 font-semibold">{admin ? "Concerns raised" : "Concerns you signed"}</h3>}
      {q.data?.map((r) => <ReportRow key={r.id} r={r} c={c} admin={admin} />)}
      {admin && q.isSuccess && q.data.length === 0 && <Empty>No concerns raised.</Empty>}
    </section>
  );
}

function ReportRow({ r, c, admin }: { r: SafetyReport; c: Campaign; admin: boolean }) {
  const [reply, setReply] = useState(r.response);
  const patch = useAction((status: string) => api.patch(`/safety-reports/${r.id}`, { status, response: reply }), [["safety-reports", c.id]]);
  return (
    <div className="space-y-1 rounded border border-ink-700/15 p-2">
      <div className="flex flex-wrap gap-2 text-xs text-ink-500">
        <span>{fmtDateTime(r.created_at)}</span>
        <span>{r.author_name ?? "Anonymous"}</span>
        {r.adventure_id && (
          <Link className="underline" to={`/c/${c.id}/adventures/${r.adventure_id}`}>
            {r.adventure_title}
          </Link>
        )}
        <span className={`badge ${r.status === "open" ? "bg-warn-bg text-warn-text" : "bg-moss-600 text-parchment-50"}`}>
          {r.status === "open" ? "Open" : "Resolved"}
        </span>
      </div>
      <p className="whitespace-pre-wrap">{r.text}</p>
      {admin ? (
        <div className="space-y-1">
          <textarea
            className="input w-full"
            rows={2}
            placeholder={r.author_name ? "Reply (they'll be told when you resolve it)" : "Notes for the other admins"}
            value={reply}
            onChange={(e) => setReply(e.target.value)}
          />
          <button className="btn" onClick={() => patch.mutate(r.status === "open" ? "resolved" : "open")}>
            {r.status === "open" ? "Mark resolved" : "Reopen"}
          </button>
          <ErrorText error={patch.error} />
        </div>
      ) : (
        r.response && <p className="text-moss-700">Admins: {r.response}</p>
      )}
    </div>
  );
}

export default function SafetyPage() {
  const c = useOutletContext<Campaign>();
  return (
    <div className="page-narrow">
      <PageHeader icon="checked-shield" title="Table safety">
        What this table leaves out, what you need, and how to speak up.
      </PageHeader>
      <TableRules c={c} />
      <MyLimitsCard c={c} />
      <Concerns c={c} />
    </div>
  );
}

/** On an adventure, for its DM: what the people signed up have asked for. */
export function PartySafetyPanel({ advId }: { advId: string }) {
  const q = useQuery({ queryKey: ["adventures", "party-safety", advId], queryFn: () => api.get<PartySafety>(`/adventures/${advId}/party-safety`) });
  if (!q.data || (q.data.members.length === 0 && q.data.conflicts.length === 0)) return null;
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="text-xl">The party's limits</h2>
      {q.data.conflicts.length > 0 && (
        <p className="rounded bg-warn-bg p-2 text-warn-text">
          This adventure's content notes include someone's line: {q.data.conflicts.join(", ")}. Talk to them, or change the plan.
        </p>
      )}
      <ul className="space-y-1">
        {q.data.members.map((m) => (
          <li key={m.user_id}>
            <span className="font-medium">{m.name}</span>
            {m.lines.length > 0 && <span> · lines: {m.lines.join(", ")}</span>}
            {m.veils.length > 0 && <span> · veils: {m.veils.join(", ")}</span>}
            {m.note && <div className="text-ink-700">{m.note}</div>}
          </li>
        ))}
      </ul>
    </section>
  );
}
