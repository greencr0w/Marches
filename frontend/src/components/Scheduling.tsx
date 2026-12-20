import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { fmtDateTime, sessionTime, WEEKDAYS } from "../lib/time";
import type { Adventure, AdventureSeries, CalendarLinks, Campaign, TimePoll } from "../lib/types";
import { Empty, ErrorText } from "./ui";

/** Campaign-local "2026-12-24T19:30" to a readable date, without the viewer's zone shifting it. */
function localLabel(local: string) {
  const [d, t] = local.split("T");
  const date = new Date(`${d}T12:00:00Z`);
  return `${new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }).format(date)}, ${t}`;
}

export const usePolls = (cid: string, status = "open") =>
  useQuery({
    queryKey: ["adventures", "polls", cid, status],
    queryFn: () => api.get<TimePoll[]>(`/campaigns/${cid}/time-polls?status=${status}`),
  });

export const useSeries = (cid: string, enabled: boolean) =>
  useQuery({
    queryKey: ["adventures", "series", cid],
    queryFn: () => api.get<AdventureSeries[]>(`/campaigns/${cid}/series`),
    enabled,
  });

// ---- calendar links -----------------------------------------------------------------------------

export function CalendarPanel({ c }: { c: Campaign }) {
  const q = useQuery({ queryKey: ["me-calendar"], queryFn: () => api.get<CalendarLinks>("/me/calendar") });
  const reset = useAction(() => api.post("/me/calendar/reset"), [["me-calendar"]]);
  const [copied, setCopied] = useState("");
  if (!q.data) return <ErrorText error={q.error} />;
  const rows: [string, string, string][] = [
    ["mine", "My adventures", "Everything you're signed up for or running, in all your campaigns."],
    ["camp", `All of ${c.name}`, "Every adventure you can see in this campaign, to spot one worth joining."],
  ];
  const url = (k: string) => (k === "mine" ? q.data.url : q.data.campaign_urls[c.id] ?? "");
  const webcal = (u: string) => u.replace(/^https?:/, "webcal:");
  return (
    <section className="card space-y-3">
      <h2 className="font-semibold">Add adventures to your calendar</h2>
      <p className="text-sm text-ink-700">
        Paste one of these addresses into Google Calendar (Other calendars → From URL), Apple Calendar (File → New Calendar
        Subscription) or Outlook (Add calendar → Subscribe from web). Calendars check for changes every hour or so, so new times
        and cancellations show up by themselves.
      </p>
      {rows.map(([k, label, help]) => (
        <div key={k} className="space-y-1">
          <div className="font-medium">{label}</div>
          <div className="text-xs text-ink-500">{help}</div>
          <div className="flex flex-wrap gap-2">
            <input className="input min-w-0 flex-1 font-mono text-xs" readOnly value={url(k)} onFocus={(e) => e.target.select()} />
            <button
              className="btn"
              onClick={() => navigator.clipboard?.writeText(url(k)).then(() => setCopied(k))}
            >
              {copied === k ? "Copied" : "Copy"}
            </button>
            <a className="btn" href={webcal(url(k))}>
              Open in calendar app
            </a>
          </div>
        </div>
      ))}
      <p className="text-xs text-ink-500">
        Anyone with these addresses can see the adventures in them, so keep them to yourself.{" "}
        <button
          className="underline"
          onClick={() => {
            if (window.confirm("Make new addresses? Calendars using the old ones will stop updating until you add the new ones."))
              reset.mutate(undefined);
          }}
        >
          Make new addresses
        </button>
      </p>
      <ErrorText error={reset.error} />
    </section>
  );
}

// ---- time polls ---------------------------------------------------------------------------------

export function PollsView({ c }: { c: Campaign }) {
  const [past, setPast] = useState(false);
  const q = usePolls(c.id, past ? "closed" : "open");
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-sm">
        <p className="flex-1 text-ink-700">
          DMs ask here when people could play. Tick every time that works for you; the DM picks one and opens signups.
        </p>
        <button className="btn" onClick={() => setPast(!past)}>
          {past ? "Show open polls" : "Show decided polls"}
        </button>
      </div>
      {q.isSuccess && q.data.length === 0 && <Empty>{past ? "No decided polls yet." : "No open polls right now."}</Empty>}
      {q.data?.map((p) => <PollCard key={p.id} p={p} />)}
      <ErrorText error={q.error} />
    </div>
  );
}

function PollCard({ p }: { p: TimePoll }) {
  const [mine, setMine] = useState<Set<number> | null>(null);
  const picked = mine ?? new Set(p.my_choices ?? []);
  const inv = [["adventures"]];
  const vote = useAction((choices: number[]) => api.put(`/time-polls/${p.id}/vote`, { choices }), inv);
  const close = useAction((b: { choice: number; publish: boolean }) => api.post(`/time-polls/${p.id}/close`, b), inv);
  const cancel = useAction(() => api.del(`/time-polls/${p.id}`), inv);
  const best = Math.max(0, ...p.options.map((o) => o.votes));
  const dirty = mine !== null;

  return (
    <section className="card space-y-2">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-lg font-semibold">{p.title}</h3>
        {p.status === "closed" && <span className="badge bg-moss-600 text-parchment-50">Decided</span>}
        {p.status === "open" && !p.voting_open && <span className="badge bg-warn-bg text-warn-text">Voting closed</span>}
        <span className="ml-auto text-sm text-ink-500">
          {p.respondents} answered{p.closes_at && p.voting_open ? ` · closes ${fmtDateTime(p.closes_at)}` : ""}
        </span>
      </div>
      {p.note && <p className="text-sm whitespace-pre-wrap">{p.note}</p>}
      <ul className="space-y-1">
        {p.options.map((o) => {
          const on = picked.has(o.index);
          return (
            <li
              key={o.index}
              className={`flex flex-wrap items-center gap-2 rounded border px-2 py-1 ${p.chosen === o.index ? "border-moss-600 bg-moss-600/10" : "border-ink-700/15"}`}
            >
              {p.voting_open ? (
                <label className="flex flex-1 cursor-pointer items-center gap-2">
                  <input
                    type="checkbox"
                    checked={on}
                    onChange={() => {
                      const n = new Set(picked);
                      if (on) n.delete(o.index);
                      else n.add(o.index);
                      setMine(n);
                    }}
                  />
                  <span>{sessionTime(o.at, p.timezone)}</span>
                </label>
              ) : (
                <span className="flex-1">{sessionTime(o.at, p.timezone)}</span>
              )}
              <span className={`text-sm ${o.votes === best && best > 0 ? "font-semibold" : "text-ink-700"}`} title={o.voters.join(", ")}>
                {o.votes} can make it
              </span>
              <span className="text-xs text-ink-500" title="From the weekly availability grid">
                · {o.usually_free} usually free
              </span>
              {p.can_manage && p.status === "open" && (
                <button
                  className="btn text-xs"
                  onClick={() => {
                    if (window.confirm("Use this time and open signups now? Everyone who answered will be told."))
                      close.mutate({ choice: o.index, publish: true });
                  }}
                >
                  Pick this time
                </button>
              )}
              {o.voters.length > 0 && <div className="w-full text-xs text-ink-500">{o.voters.join(", ")}</div>}
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap gap-2">
        {p.voting_open && (
          <button
            className="btn btn-primary"
            disabled={!dirty || vote.isPending}
            onClick={() => vote.mutate([...picked], { onSuccess: () => setMine(null) })}
          >
            {p.my_choices === null ? "Send my answer" : "Update my answer"}
          </button>
        )}
        {p.voting_open && picked.size === 0 && p.my_choices === null && (
          <button className="btn" onClick={() => vote.mutate([])}>
            None of these work
          </button>
        )}
        {p.status === "closed" && (
          <Link className="btn" to={`/c/${p.campaign_id}/adventures/${p.adventure_id}`}>
            Go to the adventure
          </Link>
        )}
        {p.can_manage && p.status === "open" && (
          <button className="btn btn-danger ml-auto" onClick={() => window.confirm("Cancel this poll?") && cancel.mutate(undefined)}>
            Cancel poll
          </button>
        )}
      </div>
      <ErrorText error={vote.error ?? close.error ?? cancel.error} />
    </section>
  );
}

/** DM tool on a draft adventure: offer a few times and let players vote. */
export function PollForm({ a, onDone }: { a: Adventure; onDone: () => void }) {
  const [opts, setOpts] = useState<string[]>(["", "", ""]);
  const [title, setTitle] = useState(a.title);
  const [note, setNote] = useState("");
  const [closes, setCloses] = useState("");
  const nav = useNavigate();
  const create = useAction(
    () =>
      api.post(`/adventures/${a.id}/time-poll`, {
        options_local: opts.filter(Boolean),
        title,
        note,
        closes_at_local: closes || null,
      }),
    [["adventures"]],
  );
  return (
    <div className="space-y-2 rounded border border-ink-700/15 p-3">
      <p className="text-sm text-ink-700">
        Players see only this title and note, not the draft. Times are in {a.timezone}.
      </p>
      <label className="block text-sm">
        Title players see
        <input className="input w-full" value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label className="block text-sm">
        Note (optional)
        <textarea className="input w-full" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="space-y-1 text-sm">
        <div>Times to offer</div>
        {opts.map((o, i) => (
          <input
            key={i}
            type="datetime-local"
            className="input mr-2"
            value={o}
            onChange={(e) => setOpts(opts.map((x, j) => (j === i ? e.target.value : x)))}
          />
        ))}
        {opts.length < 8 && (
          <button className="btn text-xs" onClick={() => setOpts([...opts, ""])}>
            Add another time
          </button>
        )}
      </div>
      <label className="block text-sm">
        Stop taking answers at (optional)
        <input type="datetime-local" className="input ml-2" value={closes} onChange={(e) => setCloses(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <button
          className="btn btn-primary"
          disabled={opts.filter(Boolean).length < 2 || create.isPending}
          onClick={() =>
            create.mutate(undefined, {
              onSuccess: () => {
                onDone();
                nav(`/c/${a.campaign_id}/adventures?tab=polls`);
              },
            })
          }
        >
          Ask players
        </button>
        <button className="btn" onClick={onDone}>
          Never mind
        </button>
      </div>
      <ErrorText error={create.error} />
    </div>
  );
}

// ---- repeating adventures -----------------------------------------------------------------------

const everyLabel = (n: number) => (n === 1 ? "Every week" : n === 2 ? "Every other week" : `Every ${n} weeks`);

/** DM tool on an adventure with a time: repeat it. */
export function SeriesForm({ a, onDone }: { a: Adventure; onDone: () => void }) {
  const [every, setEvery] = useState(1);
  const [lead, setLead] = useState(7);
  const [until, setUntil] = useState("");
  const start = useAction(
    () => api.post(`/adventures/${a.id}/series`, { every_weeks: every, post_days_before: lead, until: until || null }),
    [["adventures"]],
  );
  const day = a.starts_at_local ? WEEKDAYS[(new Date(`${a.starts_at_local.slice(0, 10)}T12:00:00Z`).getUTCDay() + 6) % 7] : "";
  return (
    <div className="space-y-2 rounded border border-ink-700/15 p-3 text-sm">
      <p className="text-ink-700">
        Marches will post a copy of this adventure on the same day and time ({day} {a.starts_at_local?.slice(11)}, {a.timezone}).
        Each copy takes its details from the latest one, so edit the newest to change the rest.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <select className="input" value={every} onChange={(e) => setEvery(Number(e.target.value))}>
          {[1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              {everyLabel(n)}
            </option>
          ))}
        </select>
        <label>
          Open signups
          <input type="number" min={0} max={60} className="input mx-1 w-16" value={lead} onChange={(e) => setLead(Number(e.target.value))} />
          days before
        </label>
        <label>
          Last date (optional)
          <input type="date" className="input ml-1" value={until} onChange={(e) => setUntil(e.target.value)} />
        </label>
      </div>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={start.isPending} onClick={() => start.mutate(undefined, { onSuccess: onDone })}>
          Start repeating
        </button>
        <button className="btn" onClick={onDone}>
          Never mind
        </button>
      </div>
      <ErrorText error={start.error} />
    </div>
  );
}

export function SeriesView({ c }: { c: Campaign }) {
  const q = useSeries(c.id, true);
  return (
    <div className="space-y-3">
      <p className="text-sm text-ink-700">
        Adventures that repeat. To start one, open an adventure with a time and choose “Repeat it” under DM tools.
      </p>
      {q.isSuccess && q.data.length === 0 && <Empty>Nothing repeats yet.</Empty>}
      {q.data?.map((s) => <SeriesCard key={s.id} s={s} />)}
      <ErrorText error={q.error} />
    </div>
  );
}

function SeriesCard({ s }: { s: AdventureSeries }) {
  const inv = [["adventures"]];
  const patch = useAction((b: Partial<AdventureSeries>) => api.patch(`/series/${s.id}`, b), inv);
  const stop = useAction(() => api.del(`/series/${s.id}`), inv);
  const skip = (d: string) => patch.mutate({ skip_dates: [...s.skip_dates, d] });
  const unskip = (d: string) => patch.mutate({ skip_dates: s.skip_dates.filter((x) => x !== d) });
  return (
    <section className="card space-y-2">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-lg font-semibold">
          {s.latest_adventure_id ? <Link to={`/c/${s.campaign_id}/adventures/${s.latest_adventure_id}`}>{s.title}</Link> : s.title}
        </h3>
        {s.paused && <span className="badge bg-warn-bg text-warn-text">Paused</span>}
        <span className="ml-auto text-sm text-ink-700">
          {everyLabel(s.every_weeks)}, {WEEKDAYS[s.weekday]} {s.time_local} · signups open {s.post_days_before} days ahead
        </span>
      </div>
      <div className="text-sm">
        <div className="text-ink-500">
          {s.created_count} posted so far{s.until ? ` · last one by ${s.until}` : ""}
          {s.max_occurrences ? ` · ${s.max_occurrences} in all` : ""}
        </div>
        <div className="mt-1 flex flex-wrap gap-2">
          {s.next_local.map((d) => (
            <span key={d} className="badge bg-parchment-200">
              {localLabel(d)}
              {s.can_manage && (
                <button className="ml-1 underline" title="Don't run this date" onClick={() => skip(d.slice(0, 10))}>
                  skip
                </button>
              )}
            </span>
          ))}
          {s.skip_dates.map((d) => (
            <span key={d} className="badge bg-ink-500/20 line-through" title="Skipped">
              {localLabel(`${d}T${s.time_local}`)}
              {s.can_manage && (
                <button className="ml-1 underline no-underline" onClick={() => unskip(d)}>
                  undo
                </button>
              )}
            </span>
          ))}
        </div>
      </div>
      {s.can_manage && (
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={() => patch.mutate({ paused: !s.paused })}>
            {s.paused ? "Resume" : "Pause"}
          </button>
          <button
            className="btn btn-danger ml-auto"
            onClick={() => window.confirm("Stop repeating? Adventures already posted stay.") && stop.mutate(undefined)}
          >
            Stop repeating
          </button>
        </div>
      )}
      <ErrorText error={patch.error ?? stop.error} />
    </section>
  );
}
