import { Link } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import type { GameIcon } from "../art/gameIcons.generated";
import { useAdventureFields } from "../lib/queries";
import { relative, sessionTime } from "../lib/time";
import type { Adventure } from "../lib/types";
import { AdventureFieldChips } from "./AdventureFields";
import { AdventureStateBadge, SignupBadge } from "./ui";

/** The session's date as a tear-off calendar leaf, in the campaign's own time zone. */
export function DateLeaf({ iso, tz }: { iso: string | null; tz: string }) {
  const part = (o: Intl.DateTimeFormatOptions) => (iso ? new Intl.DateTimeFormat(undefined, { ...o, timeZone: tz }).format(new Date(iso)) : "");
  return (
    <span aria-hidden className="flex w-14 shrink-0 flex-col self-start overflow-hidden rounded-md border border-ink-700/25 bg-parchment-100 text-center">
      <span className="bg-ink-700 py-0.5 text-xs font-semibold text-parchment-50">{iso ? part({ month: "short" }) : "Date"}</span>
      <span className="pt-1 text-xl leading-tight font-semibold text-ink-900">{iso ? part({ day: "numeric" }) : "?"}</span>
      <span className="pb-1 text-xs text-ink-700">{iso ? part({ weekday: "short" }) : "to come"}</span>
    </span>
  );
}

/** One small hex per seat, filled as people join. Bigger parties just get the numbers. */
export function Seats({ taken, max }: { taken: number; max: number }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {max <= 8 && (
        <span aria-hidden className="inline-flex gap-0.5">
          {Array.from({ length: max }, (_, i) => (
            <span key={i} className={`hex h-3 w-2.5 ${i < taken ? "bg-moss-600" : "bg-ink-700/25"}`} />
          ))}
        </span>
      )}
      <span>
        {taken}/{max} seats
      </span>
    </span>
  );
}

export function Fact({ icon, children }: { icon: GameIcon; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <GameIconSvg name={icon} className="h-4 w-4 shrink-0 text-ink-500" />
      <span>{children}</span>
    </span>
  );
}

export function AdventureCard({ a, cid }: { a: Adventure; cid: string }) {
  const fields = useAdventureFields(cid).data ?? [];
  const route = [a.hub_name ?? a.start_hex_label, a.destination].filter(Boolean).join(" → ");
  const soon = a.starts_at && ["open", "full", "scheduled"].includes(a.state);
  return (
    <Link to={`/c/${cid}/adventures/${a.id}`} className="card flex gap-4">
      <DateLeaf iso={a.starts_at} tz={a.timezone} />
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <h3 className="text-xl leading-tight">{a.title}</h3>
          <AdventureStateBadge state={a.state} />
          {a.my_signup && <SignupBadge status={a.my_signup.status} position={a.my_signup.waitlist_position} />}
          {!a.visible_to_players && a.status !== "draft" && <span className="badge badge-secret">Hidden from players</span>}
        </div>
        <p className="text-sm text-ink-700">
          {sessionTime(a.starts_at, a.timezone)}
          {soon && <span className="text-ink-500"> · {relative(a.starts_at!)}</span>}
        </p>
        {a.summary && <p className="line-clamp-2 max-w-prose font-serif text-sm">{a.summary}</p>}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-700">
          <Seats taken={a.confirmed} max={a.max_players} />
          {a.waitlisted > 0 && <span>{a.waitlisted} waiting</span>}
          {a.pending > 0 && <span className="badge badge-warn">{a.pending} to approve</span>}
          <span>
            Levels {a.level_min}–{a.level_max}
          </span>
          {route && <Fact icon="direction-sign">{route}</Fact>}
          <span>DM {a.dm_name ?? "not set"}</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-sm empty:hidden">
          {a.my_line_matches?.length > 0 && <span className="badge badge-warn">Includes your line: {a.my_line_matches.join(", ")}</span>}
          <AdventureFieldChips defs={fields} values={a.attributes ?? {}} />
          {a.tags.map((t) => (
            <span key={t} className="badge badge-plain">
              {t}
            </span>
          ))}
          {a.content_notes?.length > 0 && <span className="text-xs text-ink-500">Content: {a.content_notes.join(", ")}</span>}
        </div>
      </div>
    </Link>
  );
}
