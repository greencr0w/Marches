import type { ReactNode } from "react";
import { GameIconSvg } from "../art/MapArt";
import { HexEmblem } from "../art/HexScene";
import type { GameIcon } from "../art/gameIcons.generated";
import { classIcon } from "../art/uiIcons";
import type { EntryKind, EntryStatus, Role } from "../lib/types";

export function RoleBadge({ role }: { role: Role }) {
  const style = {
    admin: "badge-plain",
    dm: "badge-bad",
    player: "badge-ok",
  }[role];
  return <span className={`badge ${style}`}>{role === "dm" ? "DM" : role[0].toUpperCase() + role.slice(1)}</span>;
}

export function KindBadge({ kind, status }: { kind: EntryKind; status: EntryStatus }) {
  if (kind === "dm_private") return <span className="badge badge-secret">DM only</span>;
  if (kind === "official") return <span className="badge badge-ok">Canon</span>;
  return (
    <span className="badge badge-plain">
      Player account{status === "approved" ? " · DM approved" : ""}
    </span>
  );
}

export function StatusBadge({ status }: { status: EntryStatus }) {
  if (status === "approved") return null;
  const style = {
    draft: "badge-plain",
    submitted: "badge-warn",
    rejected: "badge-bad",
  }[status];
  const label = { draft: "Draft", submitted: "Awaiting review", rejected: "Returned" }[status];
  return <span className={`badge ${style}`}>{label}</span>;
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="text-sm text-blood-600">{error instanceof Error ? error.message : String(error)}</p>;
}

export function Empty({ children, icon = "scroll-unfurled" }: { children: ReactNode; icon?: GameIcon }) {
  return (
    <div className="flex flex-col items-center gap-3 px-4 py-8 text-center text-sm text-ink-700">
      <HexEmblem icon={icon} size={56} className="bg-parchment-200 text-ink-500" />
      <p className="max-w-prose">{children}</p>
    </div>
  );
}

/** The top of every section: what this page is, one line on what it's for, and its main actions. */
export function PageHeader({ icon, title, children, actions }: { icon: GameIcon; title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-3">
      <HexEmblem icon={icon} />
      <div className="min-w-0 flex-1 basis-56">
        <h1 className="text-3xl leading-tight">{title}</h1>
        {children && <p className="max-w-prose text-sm text-ink-700">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** Switches between views of one section. `count` is for things waiting, so 0 shows nothing. */
export function Tabs<T extends string>({ label, tabs, value, onChange }: { label: string; tabs: [T, string, number?][]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {tabs.map(([t, text, count]) => (
        <button key={t} className={`tab ${value === t ? "is-on" : ""}`} aria-pressed={value === t} onClick={() => onChange(t)}>
          {text}
          {!!count && <span className="badge badge-warn px-1.5">{count}</span>}
        </button>
      ))}
    </div>
  );
}

const CHAR_STATUS: Record<string, [string, string]> = {
  pending: ["Awaiting approval", "badge-warn"],
  rejected: ["Returned", "badge-bad"],
  active: ["Active", "badge-ok"],
  retired: ["Retired", "badge-plain"],
  deceased: ["Deceased", "badge-secret"],
  missing: ["Missing", "badge-plain"],
};

export function CharStatusBadge({ status }: { status: string }) {
  const [label, style] = CHAR_STATUS[status] ?? [status, ""];
  return <span className={`badge ${style}`}>{label}</span>;
}

/** A character's token: their picture on a hex, or their class's symbol until they have one. */
export function Portrait({ id, name, cls, size = 48 }: { id: string | null; name: string; cls?: string; size?: number }) {
  const icon = classIcon(cls);
  return (
    <span className="hex inline-flex shrink-0 items-center justify-center bg-ink-700/60" style={{ width: size * 0.9, height: size }}>
      <span
        className="hex flex items-center justify-center overflow-hidden bg-parchment-300 text-ink-700"
        style={{ width: size * 0.9 - 4, height: size - 4 }}
      >
        {id ? (
          <img src={`/api/media/${id}`} alt="" className="h-full w-full object-cover" />
        ) : icon ? (
          <GameIconSvg name={icon} style={{ width: size * 0.52, height: size * 0.52 }} />
        ) : (
          <span className="font-display" style={{ fontSize: size * 0.45 }}>
            {name.slice(0, 1).toUpperCase()}
          </span>
        )}
      </span>
    </span>
  );
}

const ADV_STATE: Record<string, [string, string]> = {
  draft: ["Draft", "badge-plain"],
  scheduled: ["Scheduled", "badge-plain"],
  open: ["Open", "badge-ok"],
  full: ["Full", "badge-warn"],
  completed: ["Completed", "badge-plain"],
  cancelled: ["Cancelled", "badge-bad"],
};

export function AdventureStateBadge({ state }: { state: string }) {
  const [label, style] = ADV_STATE[state] ?? [state, ""];
  return <span className={`badge ${style}`}>{label}</span>;
}

const SIGNUP: Record<string, [string, string]> = {
  pending: ["Awaiting DM", "badge-warn"],
  confirmed: ["Confirmed", "badge-ok"],
  waitlisted: ["Waitlist", "badge-plain"],
  attended: ["Attended", "badge-plain"],
  no_show: ["No-show", "badge-bad"],
  withdrawn: ["Withdrawn", "badge-plain"],
  rejected: ["Not accepted", "badge-plain"],
};

export function SignupBadge({ status, position }: { status: string; position?: number | null }) {
  const [label, style] = SIGNUP[status] ?? [status, ""];
  return (
    <span className={`badge ${style}`}>
      {label}
      {status === "waitlisted" && position ? ` #${position}` : ""}
    </span>
  );
}
