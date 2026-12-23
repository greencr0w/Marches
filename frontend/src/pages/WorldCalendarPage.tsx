import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { ErrorText, PageHeader } from "../components/ui";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import type { Campaign, WorldCalendar } from "../lib/types";
import { type CalShape, parts, toDay } from "../lib/worldcal";

export const useWorldCalendar = (cid: string) =>
  useQuery({ queryKey: ["world-calendar", cid], queryFn: () => api.get<WorldCalendar>(`/campaigns/${cid}/world-calendar`) });

/** "In the world: …" for the dashboard. */
export function WorldDateLine({ c }: { c: Campaign }) {
  const q = useWorldCalendar(c.id);
  if (!q.data) return null;
  if (!q.data.configured)
    return q.data.can_edit ? (
      <Link className="text-sm text-ink-500 underline" to={`/c/${c.id}/calendar`}>
        Set up the world calendar
      </Link>
    ) : null;
  return (
    <Link className="text-sm text-ink-700" to={`/c/${c.id}/calendar`}>
      In the world it is <span className="font-semibold">{q.data.today_label}</span>
    </Link>
  );
}

/** Year, month and day pickers for a world-calendar date. */
export function WorldDatePicker({ cal, value, onChange }: { cal: CalShape; value: number | null; onChange: (d: number | null) => void }) {
  const p = value === null ? null : parts(cal, value);
  const [year, setYear] = useState(p?.year ?? 1);
  const [month, setMonth] = useState(p?.month ?? 1);
  const [day, setDay] = useState(p?.day ?? 1);
  const push = (y: number, m: number, d: number) => {
    const dd = Math.min(d, cal.months[m - 1]?.days ?? 1);
    setYear(y);
    setMonth(m);
    setDay(dd);
    onChange(toDay(cal, y, m, dd));
  };
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <select className="input w-auto" aria-label="Day" value={day} onChange={(e) => push(year, month, +e.target.value)}>
        {Array.from({ length: cal.months[month - 1]?.days ?? 1 }, (_, i) => (
          <option key={i} value={i + 1}>
            {i + 1}
          </option>
        ))}
      </select>
      <select className="input w-auto" aria-label="Month" value={month} onChange={(e) => push(year, +e.target.value, day)}>
        {cal.months.map((m, i) => (
          <option key={i} value={i + 1}>
            {m.name}
          </option>
        ))}
      </select>
      <input className="input w-24" type="number" min={1} aria-label="Year" value={year} onChange={(e) => push(Math.max(1, +e.target.value || 1), month, day)} />
      {cal.era && <span>{cal.era}</span>}
    </span>
  );
}

function Advance({ c, cal }: { c: Campaign; cal: WorldCalendar }) {
  const inv = [["world-calendar", c.id]];
  const adv = useAction((b: { days?: number; to?: { year: number; month: number; day: number } }) => api.post(`/campaigns/${c.id}/world-calendar/advance`, b), inv);
  const [days, setDays] = useState(1);
  const [target, setTarget] = useState<number | null>(null);
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="text-xl">Move the date on</h2>
      <p className="text-ink-700">
        {cal.pace === "real"
          ? "This world moves one day for every real day. You can still jump it forward or back."
          : "This world's date only moves when a DM moves it, or when an adventure is completed with the days it took."}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {[1, 7, 30].map((n) => (
          <button key={n} className="btn" onClick={() => adv.mutate({ days: n })}>
            +{n} {n === 1 ? "day" : "days"}
          </button>
        ))}
        <input className="input w-20" type="number" value={days} onChange={(e) => setDays(+e.target.value)} />
        <button className="btn" onClick={() => adv.mutate({ days })}>
          Move by {days} {Math.abs(days) === 1 ? "day" : "days"}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span>Set to</span>
        <WorldDatePicker key={cal.today_day} cal={cal} value={cal.today_day} onChange={setTarget} />
        <button
          className="btn"
          disabled={target === null || target === cal.today_day}
          onClick={() => {
            const p = parts(cal, target!);
            adv.mutate({ to: { year: p.year, month: p.month, day: p.day } });
          }}
        >
          Set date
        </button>
      </div>
      <ErrorText error={adv.error} />
    </section>
  );
}

type Draft = { months: { name: string; days: number }[]; weekdays: string; era: string; first_weekday: number; pace: "real" | "manual"; today: number | null };

function Editor({ c, cal, onDone }: { c: Campaign; cal: WorldCalendar; onDone: () => void }) {
  const [d, setD] = useState<Draft>(() => ({
    months: cal.configured ? cal.months : cal.presets.earthlike.months,
    weekdays: (cal.configured ? cal.weekdays : cal.presets.earthlike.weekdays).join(", "),
    era: cal.era,
    first_weekday: cal.first_weekday,
    pace: cal.pace,
    today: cal.today_day ?? 0,
  }));
  const shape: CalShape = { months: d.months, weekdays: d.weekdays.split(",").map((x) => x.trim()).filter(Boolean), era: d.era, first_weekday: d.first_weekday };
  const save = useAction(() => {
    const p = parts(shape, Math.max(0, d.today ?? 0));
    return api.put(`/campaigns/${c.id}/world-calendar`, {
      months: d.months,
      weekdays: shape.weekdays,
      era: d.era,
      first_weekday: d.first_weekday,
      pace: d.pace,
      today: { year: p.year, month: p.month, day: p.day },
    });
  }, [["world-calendar", c.id]]);
  const setMonth = (i: number, m: Partial<{ name: string; days: number }>) =>
    setD({ ...d, months: d.months.map((x, j) => (j === i ? { ...x, ...m } : x)), today: m.days === undefined ? d.today : 0 });
  const lbl = "text-xs font-semibold text-ink-500 uppercase";
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="text-xl">Set up the calendar</h2>
      <div className="flex flex-wrap items-center gap-2">
        <span>Start from</span>
        {Object.entries(cal.presets).map(([k, p]) => (
          <button key={k} className="btn" onClick={() => setD({ ...d, months: p.months, weekdays: p.weekdays.join(", "), today: 0 })}>
            {k === "earthlike" ? "Earth-like (12 months)" : "Twelve months of 30 days and festivals"}
          </button>
        ))}
      </div>
      <div>
        <div className={lbl}>Months, in order (a 1-day month is a festival day)</div>
        <ol className="mt-1 grid gap-1 sm:grid-cols-2">
          {d.months.map((m, i) => (
            <li key={i} className="flex gap-1">
              <input className="input flex-1" value={m.name} maxLength={40} onChange={(e) => setMonth(i, { name: e.target.value })} />
              <input className="input w-20" type="number" min={1} max={400} value={m.days} onChange={(e) => setMonth(i, { days: Math.max(1, +e.target.value) })} />
              <button className="btn px-2" aria-label="Remove month" disabled={d.months.length === 1} onClick={() => setD({ ...d, months: d.months.filter((_, j) => j !== i), today: 0 })}>
                ✕
              </button>
            </li>
          ))}
        </ol>
        <button className="btn mt-1" onClick={() => setD({ ...d, months: [...d.months, { name: "New month", days: 30 }] })}>
          Add a month
        </button>
      </div>
      <label className="block space-y-1">
        <span className={lbl}>Days of the week</span>
        <input className="input w-full" value={d.weekdays} onChange={(e) => setD({ ...d, weekdays: e.target.value })} />
      </label>
      <div className="flex flex-wrap gap-4">
        <label className="space-y-1">
          <span className={`${lbl} block`}>Era after the year</span>
          <input className="input w-28" value={d.era} maxLength={20} placeholder="DR, AC…" onChange={(e) => setD({ ...d, era: e.target.value })} />
        </label>
        <label className="space-y-1">
          <span className={`${lbl} block`}>How time passes</span>
          <select className="input" value={d.pace} onChange={(e) => setD({ ...d, pace: e.target.value as Draft["pace"] })}>
            <option value="real">One world day per real day</option>
            <option value="manual">Only when a DM moves it on</option>
          </select>
        </label>
      </div>
      <div className="space-y-1">
        <span className={`${lbl} block`}>Today in the world</span>
        <WorldDatePicker key={d.months.map((m) => m.days).join(",")} cal={shape} value={d.today} onChange={(n) => setD({ ...d, today: n })} />
      </div>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={save.isPending || !shape.months.length} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          Save calendar
        </button>
        {cal.configured && (
          <button className="btn" onClick={onDone}>
            Cancel
          </button>
        )}
      </div>
      <ErrorText error={save.error} />
    </section>
  );
}

export default function WorldCalendarPage() {
  const c = useOutletContext<Campaign>();
  const q = useWorldCalendar(c.id);
  const [editing, setEditing] = useState(false);
  if (!q.data) return <ErrorText error={q.error} />;
  const cal = q.data;
  return (
    <div className="page-narrow">
      <PageHeader icon="calendar" title="World calendar">
        The date inside the story.
      </PageHeader>
      {cal.configured ? (
        <section className="card space-y-1">
          <p className="text-ink-500">Today in the world</p>
          <p className="font-display text-2xl">{cal.today_label}</p>
          <p className="text-sm text-ink-700">
            {cal.months.length} months, {cal.months.reduce((n, m) => n + m.days, 0)} days a year
            {cal.weekdays.length ? `, ${cal.weekdays.length}-day weeks` : ""}.{" "}
            {cal.pace === "real" ? "One world day passes each real day." : "The date moves when a DM moves it."} Completed adventures are dated in it.
          </p>
          {cal.can_edit && !editing && (
            <button className="btn mt-2" onClick={() => setEditing(true)}>
              Change the calendar
            </button>
          )}
        </section>
      ) : (
        !cal.can_edit && <p className="text-ink-500">An admin hasn't set up this world's calendar yet.</p>
      )}
      {cal.can_edit && (editing || !cal.configured) && <Editor c={c} cal={cal} onDone={() => setEditing(false)} />}
      {cal.configured && cal.can_advance && !editing && <Advance c={c} cal={cal} />}
    </div>
  );
}
