import { useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { AdventureFieldChips, AdventureFieldFilters, fieldFilters } from "../components/AdventureFields";
import { ProposalsView } from "../components/Proposals";
import { CalendarPanel, PollsView, SeriesView, usePolls } from "../components/Scheduling";
import { AdventureStateBadge, Empty, SignupBadge } from "../components/ui";
import { type AdventureFilter, useAdventureFields, useAdventures, useMembers } from "../lib/queries";
import { sessionTime } from "../lib/time";
import type { Adventure, Campaign } from "../lib/types";

export default function AdventuresPage() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const [f, setF] = useState<AdventureFilter>({ when: "upcoming" });
  const [ff, setFf] = useState<Record<string, string>>({});
  const fields = useAdventureFields(c.id).data ?? [];
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "";
  const proposals = tab !== "";
  const openPolls = usePolls(c.id).data?.length ?? 0;
  const advs = useAdventures(c.id, { ...f, attr: fieldFilters(fields, ff) });
  const dms = (useMembers(c.id).data ?? []).filter((m) => m.role !== "player");
  const tags = [...new Set((advs.data ?? []).flatMap((a) => a.tags))].sort();

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        {(["upcoming", "past"] as const).map((w) => (
          <button
            key={w}
            className={`btn ${!proposals && f.when === w ? "bg-ink-700 text-parchment-50 hover:bg-ink-700" : ""}`}
            onClick={() => {
              setF({ ...f, when: w });
              if (proposals) setParams({});
            }}
          >
            {w === "upcoming" ? "Upcoming" : "Past"}
          </button>
        ))}
        {(
          [
            ["proposals", "Proposals"],
            ["polls", openPolls ? `Time polls (${openPolls})` : "Time polls"],
            ...(isDm ? [["repeating", "Repeating"]] : []),
            ["calendar", "Calendar"],
          ] as [string, string][]
        ).map(([k, label]) => (
          <button
            key={k}
            className={`btn ${tab === k ? "bg-ink-700 text-parchment-50 hover:bg-ink-700" : ""}`}
            onClick={() => setParams({ tab: k })}
          >
            {label}
          </button>
        ))}
        <Link className="btn" to={`/c/${c.id}/availability`}>
          Availability
        </Link>
        <span className="flex-1" />
        {isDm && (
          <>
            <Link className="btn" to={`/c/${c.id}/adventures/new?log=1`}>
              Log a past session
            </Link>
            <Link className="btn btn-primary" to={`/c/${c.id}/adventures/new`}>
              New adventure
            </Link>
          </>
        )}
      </div>
      {tab === "proposals" ? (
        <ProposalsView c={c} />
      ) : tab === "polls" ? (
        <PollsView c={c} />
      ) : tab === "repeating" ? (
        <SeriesView c={c} />
      ) : tab === "calendar" ? (
        <CalendarPanel c={c} />
      ) : (
      <>
      <div className="flex flex-wrap gap-2 text-sm">
        <input className="input w-44" placeholder="Search titles…" value={f.q ?? ""} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <input className="input w-28" type="number" min={1} max={20} placeholder="Level" value={f.level ?? ""} onChange={(e) => setF({ ...f, level: e.target.value })} />
        <select className="input w-40" value={f.dm_id ?? ""} onChange={(e) => setF({ ...f, dm_id: e.target.value || undefined })}>
          <option value="">Any DM</option>
          {dms.map((d) => (
            <option key={d.user_id} value={d.user_id}>
              {d.display_name}
            </option>
          ))}
        </select>
        {tags.length > 0 && (
          <select className="input w-36" value={f.tag ?? ""} onChange={(e) => setF({ ...f, tag: e.target.value || undefined })}>
            <option value="">Any tag</option>
            {tags.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        )}
        <AdventureFieldFilters defs={fields} value={ff} onChange={setFf} />
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={!!f.avoid_my_lines} onChange={(e) => setF({ ...f, avoid_my_lines: e.target.checked || undefined })} />
          Hide ones with my lines
        </label>
      </div>
      {advs.isSuccess && advs.data.length === 0 && (
        <Empty>{f.when === "upcoming" ? "No adventures scheduled. Nag a DM!" : "No past adventures yet."}</Empty>
      )}
      <div className="space-y-3">
        {advs.data?.map((a) => (
          <AdventureCard key={a.id} a={a} cid={c.id} />
        ))}
      </div>
      </>
      )}
    </div>
  );
}

export function AdventureCard({ a, cid }: { a: Adventure; cid: string }) {
  const fields = useAdventureFields(cid).data ?? [];
  return (
    <Link to={`/c/${cid}/adventures/${a.id}`} className="card block hover:border-moss-600">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-lg font-semibold">{a.title}</h3>
        <AdventureStateBadge state={a.state} />
        {a.my_signup && <SignupBadge status={a.my_signup.status} position={a.my_signup.waitlist_position} />}
        {!a.visible_to_players && a.status !== "draft" && <span className="badge bg-ink-900 text-parchment-50">Hidden from players</span>}
        <span className="ml-auto text-sm text-ink-700">{sessionTime(a.starts_at, a.timezone)}</span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-700">
        <span>DM {a.dm_name ?? "—"}</span>
        {a.hub_name && <span>From {a.hub_name}</span>}
        <span>
          Levels {a.level_min}–{a.level_max}
        </span>
        <span>
          {a.confirmed}/{a.max_players} seats{a.waitlisted ? ` · ${a.waitlisted} waiting` : ""}
          {a.pending ? ` · ${a.pending} to approve` : ""}
        </span>
        {(a.start_hex_label || a.destination) && (
          <span>
            {a.start_hex_label}
            {a.start_hex_label && a.destination && " → "}
            {a.destination}
          </span>
        )}
        <AdventureFieldChips defs={fields} values={a.attributes ?? {}} />
        {a.my_line_matches?.length > 0 && <span className="badge bg-warn-bg text-warn-text">Includes your line: {a.my_line_matches.join(", ")}</span>}
        {a.content_notes?.length > 0 && <span className="text-ink-500">Content: {a.content_notes.join(", ")}</span>}
        {a.tags.map((t) => (
          <span key={t} className="badge bg-parchment-200">
            {t}
          </span>
        ))}
      </div>
    </Link>
  );
}
