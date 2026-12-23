import { type ReactNode, useState } from "react";
import { Link, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import type { GameIcon } from "../art/gameIcons.generated";
import { Empty, ErrorText, PageHeader, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { WorldChanges } from "../components/SessionWorld";
import { useAction, useCharacters, useDigest, useMapView, useMaps, useSessionSummary, useTimeline } from "../lib/queries";
import { fmtDateTime, fmtDay } from "../lib/time";
import type { Campaign, CatchupChronicle, CatchupHex, CatchupSession, Digest, RewardLine } from "../lib/types";
import { TypeBadge } from "./WikiPages";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function Section({ title, children, count }: { title: string; children: ReactNode; count?: number }) {
  return (
    <section className="card space-y-2">
      <h2 className="text-xl">
        {title}
        {count !== undefined && <span className="badge badge-plain ml-2 align-middle tabular-nums">{count}</span>}
      </h2>
      {children}
    </section>
  );
}

export function SessionCard({ s, cid }: { s: CatchupSession; cid: string }) {
  return (
    <article className="space-y-1">
      <h3 className="font-semibold">
        <Link className="underline" to={`/c/${cid}/adventures/${s.id}/summary`}>
          {s.title}
        </Link>
      </h3>
      <p className="text-sm text-ink-500">
        {s.starts_at ? fmtDateTime(s.starts_at) : s.completed_at ? fmtDateTime(s.completed_at) : ""}
        {s.world_date && ` · in the world ${s.world_date}`}
        {s.dm_name && ` · DM ${s.dm_name}`}
        {s.recap_ids.length > 0 && ` · ${plural(s.recap_ids.length, "recap")}`}
      </p>
      {s.party.length > 0 && (
        <p className="text-sm">
          <span className="text-ink-500">Party: </span>
          {s.party.map((p, i) => (
            <span key={p.character_id}>
              {i > 0 && ", "}
              <Link className="underline" to={`/c/${cid}/characters/${p.character_id}`}>
                {p.name}
              </Link>
            </span>
          ))}
        </p>
      )}
      {s.summary && <p className="text-sm text-ink-700">{s.summary}</p>}
    </article>
  );
}

export function ChronicleCard({ e, cid }: { e: CatchupChronicle; cid: string }) {
  return (
    <article>
      <h3 className="font-semibold">
        <Link className="underline" to={`/c/${cid}/journal#${e.id}`}>
          {e.title}
        </Link>{" "}
        <span className={`badge align-middle ${e.kind === "official" ? "badge-ok" : "badge-plain"}`}>
          {e.kind === "official" ? "Canon" : "Player account"}
        </span>
      </h3>
      <p className="text-xs text-ink-500">
        {e.author_name ?? "Unknown"}
        {e.session_date && ` · session ${fmtDay(e.session_date)}`}
      </p>
      {e.excerpt && <p className="font-serif text-sm text-ink-900">{e.excerpt.replace(/\*\*|\[\[|\]\]/g, "")}</p>}
    </article>
  );
}

function hexName(h: CatchupHex) {
  return h.label || `${h.map_name} ${h.q},${h.r}`;
}

/** Places with names first; the unnamed hexes are only coordinates, so they stay folded away. */
function HexList({ hexes, total, cid }: { hexes: CatchupHex[]; total: number; cid: string }) {
  const chips = (list: CatchupHex[]) => (
    <ul className="flex flex-wrap gap-1.5 text-sm">
      {list.map((h) => (
        <li key={h.id}>
          <Link className="badge badge-plain hover:bg-parchment-300" to={`/c/${cid}/catchup?hex=${h.id}`} title="What happened around here">
            {hexName(h)}
          </Link>
        </li>
      ))}
    </ul>
  );
  const named = hexes.filter((h) => h.label);
  const rest = hexes.filter((h) => !h.label);
  return (
    <>
      {named.length > 0 && chips(named)}
      {rest.length > 0 && (
        <details className="space-y-2 text-sm">
          <summary className="cursor-pointer text-ink-700">
            {total - named.length} {named.length ? "more without a name" : "without a name"}
          </summary>
          {chips(rest)}
          {total > hexes.length && <p className="text-xs text-ink-500">and {total - hexes.length} more.</p>}
        </details>
      )}
    </>
  );
}

function Rewards({ rows, cid }: { rows: RewardLine[]; cid: string }) {
  const byChar = new Map<string, { name: string; parts: string[] }>();
  for (const r of rows) {
    const x = byChar.get(r.character_id) ?? { name: r.character_name, parts: [] };
    x.parts.push(`${r.amount > 0 ? "+" : ""}${r.amount} ${r.currency}`);
    byChar.set(r.character_id, x);
  }
  return (
    <ul className="space-y-0.5 text-sm">
      {[...byChar].map(([id, x]) => (
        <li key={id}>
          <Link className="font-medium underline" to={`/c/${cid}/characters/${id}`}>
            {x.name}
          </Link>
          : {x.parts.join(", ")}
        </li>
      ))}
    </ul>
  );
}

export function DigestView({ d, cid }: { d: Digest; cid: string }) {
  if (d.empty) return <Empty>Nothing new since {fmtDateTime(d.since)}.</Empty>;
  return (
    <div className="space-y-3">
      {d.sessions.length > 0 && (
        <Section title="Sessions played" count={d.sessions.length}>
          <div className="divide-y divide-ink-700/10 [&>*]:py-2">
            {d.sessions.map((s) => (
              <SessionCard key={s.id} s={s} cid={cid} />
            ))}
          </div>
        </Section>
      )}
      {d.chronicle.length > 0 && (
        <Section title="New in the chronicle" count={d.chronicle.length}>
          <div className="space-y-3">
            {d.chronicle.map((e) => (
              <ChronicleCard key={e.id} e={e} cid={cid} />
            ))}
          </div>
        </Section>
      )}
      {d.hexes_total > 0 && (
        <Section title="Newly explored" count={d.hexes_total}>
          <HexList hexes={d.hexes} total={d.hexes_total} cid={cid} />
        </Section>
      )}
      {d.wiki.length > 0 && (
        <Section title="Wiki updates" count={d.wiki.length}>
          <ul className="space-y-1 text-sm">
            {d.wiki.map((p) => (
              <li key={p.id} className="flex flex-wrap items-baseline gap-2">
                <Link className="font-medium underline" to={`/c/${cid}/wiki/${p.id}`}>
                  {p.title}
                </Link>
                <TypeBadge t={p.page_type} />
                {p.is_new && <span className="badge badge-ok">New</span>}
                {p.summary && <span className="text-ink-500">{p.summary}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {d.adventures.length > 0 && (
        <Section title="New adventures posted" count={d.adventures.length}>
          <ul className="space-y-1 text-sm">
            {d.adventures.map((a) => (
              <li key={a.id}>
                <Link className="font-medium underline" to={`/c/${cid}/adventures/${a.id}`}>
                  {a.title}
                </Link>
                {a.starts_at && <span className="text-ink-500"> · {fmtDateTime(a.starts_at)}</span>}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {d.rewards.length > 0 && (
        <Section title="Your rewards">
          <Rewards rows={d.rewards} cid={cid} />
        </Section>
      )}
    </div>
  );
}

/** Dashboard card: counts only, with a link to the full catch-up page. */
export function CatchupTeaser({ cid }: { cid: string }) {
  const d = useDigest(cid).data;
  if (!d) return null;
  const all: [number, string, string, GameIcon, string][] = [
    [d.sessions.length, "session", "sessions", "crossed-swords", "catchup"],
    [d.chronicle.length, "chronicle entry", "chronicle entries", "quill-ink", "journal"],
    [d.hexes_total, "hex explored", "hexes explored", "treasure-map", "map"],
    [d.wiki.length, "wiki update", "wiki updates", "open-book", "wiki"],
    [d.adventures.length, "new adventure", "new adventures", "direction-sign", "adventures"],
  ];
  const news = all.filter(([n]) => n > 0);
  return (
    <section aria-labelledby="since" className="space-y-3 lg:col-span-3">
      <div className="flex flex-wrap items-baseline gap-x-3">
        <h2 id="since" className="text-xl">
          Since you were last here
        </h2>
        <span className="flex-1 text-sm text-ink-500">{fmtDateTime(d.since)}</span>
        <Link className="text-sm font-medium text-moss-700 underline" to={`/c/${cid}/catchup`}>
          Read the full catch-up
        </Link>
      </div>
      {news.length === 0 ? (
        <p className="text-sm text-ink-700">Nothing new. The marches are quiet.</p>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-[repeat(auto-fit,minmax(9rem,1fr))]">
          {news.map(([n, one, many, icon, to]) => (
            <li key={to}>
              <Link to={`/c/${cid}/${to}`} className="card flex h-full items-center gap-3 p-3">
                <GameIconSvg name={icon} className="h-7 w-7 shrink-0 text-moss-700" />
                <span className="min-w-0">
                  <span className="block text-xl leading-tight font-semibold tabular-nums">{n.toLocaleString()}</span>
                  <span className="block text-xs text-ink-700">{n === 1 ? one : many}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ page

function RegionPicker({ cid, onPick }: { cid: string; onPick: (hex: string) => void }) {
  const maps = useMaps(cid);
  const [mapId, setMapId] = useState<string>();
  const current = mapId ?? maps.data?.[0]?.id;
  const view = useMapView(current, false);
  const named = (view.data?.cells ?? []).filter((x) => x.label && x.visibility === "revealed").sort((a, b) => a.label.localeCompare(b.label));
  return (
    <span className="flex flex-wrap gap-1">
      {(maps.data?.length ?? 0) > 1 && (
        <select className="input w-auto" aria-label="Map" value={current} onChange={(e) => setMapId(e.target.value)}>
          {maps.data!.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      )}
      <select className="input w-auto" aria-label="Region" value="" onChange={(e) => e.target.value && onPick(e.target.value)}>
        <option value="">Around a place…</option>
        {named.map((x) => (
          <option key={x.id} value={x.id}>
            {x.label}
          </option>
        ))}
      </select>
    </span>
  );
}

function Timeline({ cid }: { cid: string }) {
  const [pages, setPages] = useState<(string | undefined)[]>([undefined]);
  return (
    <div className="space-y-4">
      {pages.map((before, i) => (
        <TimelinePage key={before ?? "first"} cid={cid} before={before} last={i === pages.length - 1} more={(b) => setPages([...pages, b])} />
      ))}
    </div>
  );
}

function TimelinePage({ cid, before, last, more }: { cid: string; before?: string; last: boolean; more: (b: string) => void }) {
  const t = useTimeline(cid, before);
  if (!t.data) return <ErrorText error={t.error} />;
  if (!before && t.data.days.length === 0) return <Empty>No sessions or recaps yet.</Empty>;
  return (
    <>
      <ol className="relative space-y-4 border-l-2 border-ink-700/15 pl-4">
        {t.data.days.map((d) => (
          <li key={d.day} className="space-y-2">
            <span className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full bg-moss-600" aria-hidden />
            <h2 className="text-xl">{fmtDay(d.day)}</h2>
            {d.sessions.map((s) => (
              <div key={s.id} className="card">
                <SessionCard s={s} cid={cid} />
              </div>
            ))}
            {d.chronicle.map((e) => (
              <div key={e.id} className="card">
                <ChronicleCard e={e} cid={cid} />
              </div>
            ))}
          </li>
        ))}
      </ol>
      {last && t.data.next_before && (
        <button className="btn" onClick={() => more(t.data!.next_before!)}>
          Older
        </button>
      )}
    </>
  );
}

export function CatchupPage() {
  const c = useOutletContext<Campaign>();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "timeline" ? "timeline" : "new";
  const character = params.get("character") ?? undefined;
  const hex = params.get("hex") ?? undefined;
  const radius = params.get("radius") ?? "3";
  const myChars = useCharacters(c.id, { mine: true });
  const digest = useDigest(c.id, view === "new" ? { character, hex, radius: hex ? radius : undefined } : {});
  const markRead = useAction(
    (until: string) => api.post(`/campaigns/${c.id}/catchup/seen`, { at: until }),
    [["catchup", c.id]],
  );
  const set = (o: Record<string, string | null>) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(o)) if (v) p.set(k, v);
    setParams(p);
  };
  const d = digest.data;

  return (
    <div className="page-narrow">
      <PageHeader icon="sunrise" title="Catch up">
        What the world did while you were away.
      </PageHeader>
      <Tabs
        label="Catch up"
        value={view === "timeline" ? "timeline" : "new"}
        onChange={(v) => set(v === "timeline" ? { view: v } : {})}
        tabs={[
          ["new", "What's new"],
          ["timeline", "Timeline"],
        ]}
      />

      {view === "timeline" ? (
        <Timeline cid={c.id} />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {(myChars.data?.length ?? 0) > 0 && (
              <select
                className="input w-auto"
                aria-label="Since my character last played"
                value={character ?? ""}
                onChange={(e) => set({ character: e.target.value || null })}
              >
                <option value="">Since my last visit</option>
                {myChars.data!.map((ch) => (
                  <option key={ch.id} value={ch.id}>
                    Since {ch.name} last played
                  </option>
                ))}
              </select>
            )}
            <RegionPicker cid={c.id} onPick={(h) => set({ hex: h })} />
            {hex && (
              <label className="flex items-center gap-1">
                within
                <select className="input w-auto" value={radius} onChange={(e) => set({ hex, radius: e.target.value })}>
                  {[1, 2, 3, 5, 8].map((r) => (
                    <option key={r}>{r}</option>
                  ))}
                </select>
                hexes
              </label>
            )}
          </div>
          <ErrorText error={digest.error ?? markRead.error} />
          {d && (
            <>
              <p className={`text-sm text-ink-700 ${d.empty && d.scope === "campaign" ? "hidden" : ""}`}>
                {d.scope === "character" && <>What happened since <strong>{d.scope_label}</strong> last played, </>}
                {d.scope === "region" && <><strong>{d.scope_label}</strong>, </>}
                since {fmtDateTime(d.since)}.
              </p>
              <DigestView d={d} cid={c.id} />
              {d.scope === "campaign" && !d.empty && (
                <button className="btn btn-primary" disabled={markRead.isPending} onClick={() => markRead.mutate(d.until)}>
                  Mark all as read
                </button>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}

export function SessionSummaryPage() {
  const c = useOutletContext<Campaign>();
  const { advId } = useParams() as { advId: string };
  const s = useSessionSummary(c.id, advId);
  if (s.isError) return <div className="p-8">Adventure not found.</div>;
  if (!s.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const x = s.data;
  return (
    <div className="page-narrow">
      <nav className="text-sm text-ink-500">
        <Link className="underline" to={`/c/${c.id}/catchup?view=timeline`}>
          Timeline
        </Link>{" "}
        ·{" "}
        <Link className="underline" to={`/c/${c.id}/adventures/${x.id}`}>
          Adventure details
        </Link>
      </nav>
      <section className="card">
        <SessionCard s={x} cid={c.id} />
        {x.start_hex && <p className="mt-1 text-sm text-ink-500">Set out from {hexName(x.start_hex)}.</p>}
      </section>
      <Section title="Recaps" count={x.recaps.length}>
        {x.recaps.length === 0 ? (
          <p className="text-sm text-ink-500">
            Nothing written about this session yet.{" "}
            <Link className="underline" to={`/c/${c.id}/journal?compose=1&adventure=${x.id}`}>
              Write about it
            </Link>
          </p>
        ) : (
          <div className="space-y-3">
            {x.recaps.map((e) => (
              <ChronicleCard key={e.id} e={e} cid={c.id} />
            ))}
          </div>
        )}
      </Section>
      {x.world.length > 0 && (
        <Section title="What changed in the world" count={x.world.length}>
          <WorldChanges items={x.world} cid={c.id} />
        </Section>
      )}
      {x.hexes_revealed.length > 0 && (
        <Section title="Revealed during the session" count={x.hexes_revealed.length}>
          <HexList hexes={x.hexes_revealed} total={x.hexes_revealed.length} cid={c.id} />
        </Section>
      )}
      {x.rewards.length > 0 && (
        <Section title={c.my_role === "player" ? "Your rewards" : "Rewards"}>
          <Rewards rows={x.rewards} cid={c.id} />
        </Section>
      )}
    </div>
  );
}
