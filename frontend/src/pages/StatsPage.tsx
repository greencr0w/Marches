import { useQuery } from "@tanstack/react-query";
import { Link, useOutletContext } from "react-router-dom";
import { Empty } from "../components/ui";
import { api } from "../lib/api";
import type { Campaign } from "../lib/types";

interface Bar {
  label: string;
  value: number;
  id: string | null;
}

interface Stats {
  totals: {
    sessions: number;
    sessions_last_30_days: number;
    upcoming: number;
    players: number;
    dms: number;
    active_characters: number;
    retired_characters: number;
    fallen_characters: number;
    hexes_revealed: number;
    hexes_total: number | null;
    wiki_pages: number;
    chronicle_entries: number;
    average_party: number | null;
  };
  sessions_by_month: Bar[];
  top_dms: Bar[];
  top_characters: Bar[];
  top_players: Bar[];
  levels: Bar[];
  classes: Bar[];
  rewards: { key: string; name: string; amount: number }[];
  first_session: string | null;
}

function Tile({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="card">
      <div className="text-xs font-semibold tracking-wide text-ink-500 uppercase">{label}</div>
      <div className="font-display text-3xl font-bold">{typeof value === "number" ? value.toLocaleString() : value}</div>
      {note && <div className="text-xs text-ink-500">{note}</div>}
    </div>
  );
}

const MONTH = new Intl.DateTimeFormat(undefined, { month: "short" });
const monthLabel = (ym: string) => MONTH.format(new Date(`${ym}-15T12:00:00`));

/** Sessions per month: one series, so one colour, no legend; the value sits above each bar. */
function MonthChart({ bars }: { bars: Bar[] }) {
  const max = Math.max(1, ...bars.map((b) => b.value));
  return (
    <figure className="card">
      <figcaption className="mb-2 font-semibold">Sessions per month</figcaption>
      <ol className="flex h-40 items-end gap-1" aria-label="Sessions per month">
        {bars.map((b) => (
          <li key={b.label} className="group flex h-full flex-1 flex-col items-center justify-end gap-1" title={`${b.label}: ${b.value} sessions`}>
            <span className={`text-xs font-semibold ${b.value ? "" : "text-ink-500"}`}>{b.value}</span>
            <span
              className="w-full max-w-10 rounded-t bg-moss-600 transition-opacity group-hover:opacity-80"
              style={{ height: `${(b.value / max) * 100}%`, minHeight: b.value ? 4 : 1 }}
            />
            <span className="text-xs text-ink-500">{monthLabel(b.label)}</span>
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** A ranked list with a bar behind each value. The numbers are written out, so it doubles as the table. */
function BarList({ title, bars, unit, link }: { title: string; bars: Bar[]; unit: string; link?: (b: Bar) => string | null }) {
  const max = Math.max(1, ...bars.map((b) => b.value));
  return (
    <section className="card space-y-1">
      <h2 className="font-semibold">{title}</h2>
      {bars.length === 0 ? (
        <p className="text-sm text-ink-500 italic">Nothing yet.</p>
      ) : (
        <ol className="space-y-1">
          {bars.map((b) => {
            const to = link?.(b);
            return (
              <li key={b.label + (b.id ?? "")} className="grid grid-cols-[minmax(6rem,10rem)_1fr_auto] items-center gap-2 text-sm" title={`${b.label}: ${b.value} ${unit}`}>
                <span className="truncate">
                  {to ? (
                    <Link className="underline" to={to}>
                      {b.label}
                    </Link>
                  ) : (
                    b.label
                  )}
                </span>
                <span className="h-3 rounded-r bg-parchment-200">
                  <span className="block h-full rounded-r bg-moss-600" style={{ width: `${(b.value / max) * 100}%` }} />
                </span>
                <span className="w-8 text-right font-semibold tabular-nums">{b.value}</span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export default function StatsPage() {
  const c = useOutletContext<Campaign>();
  const q = useQuery({ queryKey: ["stats", c.id], queryFn: () => api.get<Stats>(`/campaigns/${c.id}/stats`) });
  if (!q.data) return <div className="p-8 text-ink-500">{q.isError ? "Couldn't load statistics." : "Loading…"}</div>;
  const s = q.data;
  const t = s.totals;
  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4">
      <header>
        <h1 className="text-2xl font-bold">Statistics</h1>
        <p className="text-sm text-ink-500">
          {s.first_session ? `Since the first session on ${new Date(s.first_session).toLocaleDateString()}. ` : ""}
          Counts only what players can see{c.my_role !== "player" ? ", except where marked" : ""}.
        </p>
      </header>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Sessions played" value={t.sessions} note={`${t.sessions_last_30_days} in the last 30 days`} />
        <Tile label="Open adventures" value={t.upcoming} />
        <Tile label="Average party" value={t.average_party ?? "—"} note="characters per session" />
        <Tile label="Members" value={t.players + t.dms} note={`${t.players} players, ${t.dms} DMs`} />
        <Tile label="Active characters" value={t.active_characters} note={`${t.retired_characters} retired, ${t.fallen_characters} fallen`} />
        <Tile
          label="Hexes explored"
          value={t.hexes_revealed}
          note={t.hexes_total !== null ? `of ${t.hexes_total.toLocaleString()} mapped (DM view)` : undefined}
        />
        <Tile label="Wiki pages" value={t.wiki_pages} note="shared with players" />
        <Tile label="Chronicle entries" value={t.chronicle_entries} />
      </div>
      {t.sessions === 0 && <Empty>No sessions completed yet. Charts fill in as adventures are played.</Empty>}
      <MonthChart bars={s.sessions_by_month} />
      <div className="grid gap-3 md:grid-cols-2">
        <BarList title="DMs by sessions run" bars={s.top_dms} unit="sessions" />
        <BarList title="Players by sessions played" bars={s.top_players} unit="sessions" />
        <BarList title="Most travelled characters" bars={s.top_characters} unit="sessions" link={(b) => (b.id ? `/c/${c.id}/characters/${b.id}` : null)} />
        <BarList title="Active characters by level" bars={s.levels.map((b) => ({ ...b, label: `Level ${b.label}` }))} unit="characters" />
        <BarList title="Classes of active characters" bars={s.classes} unit="characters" />
        <section className="card space-y-1">
          <h2 className="font-semibold">Rewards handed out after sessions</h2>
          {s.rewards.length === 0 ? (
            <p className="text-sm text-ink-500 italic">Nothing yet.</p>
          ) : (
            <dl className="grid grid-cols-2 gap-2">
              {s.rewards.map((r) => (
                <div key={r.key}>
                  <dt className="text-xs text-ink-500 uppercase">{r.name}</dt>
                  <dd className="font-display text-2xl font-bold">{r.amount.toLocaleString()}</dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      </div>
    </div>
  );
}
