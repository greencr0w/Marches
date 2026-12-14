import type { ReactNode } from "react";
import { GameIconSvg } from "../art/MapArt";
import type { EntryKind, EntryStatus, Role } from "../lib/types";

export function RoleBadge({ role }: { role: Role }) {
  const style = {
    admin: "bg-ink-700 text-parchment-50",
    dm: "bg-blood-600 text-parchment-50",
    player: "bg-moss-600 text-parchment-50",
  }[role];
  return <span className={`badge ${style}`}>{role === "dm" ? "DM" : role[0].toUpperCase() + role.slice(1)}</span>;
}

export function KindBadge({ kind, status }: { kind: EntryKind; status: EntryStatus }) {
  if (kind === "dm_private") return <span className="badge bg-ink-900 text-parchment-50">DM only</span>;
  if (kind === "official") return <span className="badge bg-moss-700 text-parchment-50">Canon</span>;
  return (
    <span className="badge bg-parchment-300 text-ink-900">
      Player account{status === "approved" ? " · DM approved" : ""}
    </span>
  );
}

export function StatusBadge({ status }: { status: EntryStatus }) {
  if (status === "approved") return null;
  const style = {
    draft: "bg-parchment-200 text-ink-700",
    submitted: "bg-warn-bg text-warn-text",
    rejected: "bg-blood-600/15 text-blood-600",
  }[status];
  const label = { draft: "Draft", submitted: "Awaiting review", rejected: "Returned" }[status];
  return <span className={`badge ${style}`}>{label}</span>;
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="text-sm text-blood-600">{error instanceof Error ? error.message : String(error)}</p>;
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 py-6 text-center text-sm text-ink-500 italic">
      <GameIconSvg name="scroll-unfurled" className="h-8 w-8 opacity-40" />
      <p>{children}</p>
    </div>
  );
}

const CHAR_STATUS: Record<string, [string, string]> = {
  pending: ["Awaiting approval", "bg-warn-bg text-warn-text"],
  rejected: ["Returned", "bg-blood-600/15 text-blood-600"],
  active: ["Active", "bg-moss-600 text-parchment-50"],
  retired: ["Retired", "bg-parchment-300 text-ink-900"],
  deceased: ["Deceased", "bg-ink-900 text-parchment-50"],
  missing: ["Missing", "bg-ink-500 text-parchment-50"],
};

export function CharStatusBadge({ status }: { status: string }) {
  const [label, style] = CHAR_STATUS[status] ?? [status, ""];
  return <span className={`badge ${style}`}>{label}</span>;
}

export function Portrait({ id, name, size = 48 }: { id: string | null; name: string; size?: number }) {
  if (id)
    return (
      <img src={`/api/media/${id}`} alt="" width={size} height={size} className="rounded-full border border-ink-700/20 object-cover" style={{ width: size, height: size }} />
    );
  return (
    <div
      className="flex items-center justify-center rounded-full border border-ink-700/20 bg-parchment-300 font-display font-bold text-ink-700"
      style={{ width: size, height: size, fontSize: size * 0.4 }}
    >
      {name.slice(0, 1).toUpperCase()}
    </div>
  );
}

const ADV_STATE: Record<string, [string, string]> = {
  draft: ["Draft", "bg-parchment-200 text-ink-700"],
  scheduled: ["Scheduled", "bg-parchment-300 text-ink-900"],
  open: ["Open", "bg-moss-600 text-parchment-50"],
  full: ["Full", "bg-warn-bg text-warn-text"],
  completed: ["Completed", "bg-ink-700 text-parchment-50"],
  cancelled: ["Cancelled", "bg-blood-600/15 text-blood-600"],
};

export function AdventureStateBadge({ state }: { state: string }) {
  const [label, style] = ADV_STATE[state] ?? [state, ""];
  return <span className={`badge ${style}`}>{label}</span>;
}

const SIGNUP: Record<string, [string, string]> = {
  pending: ["Awaiting DM", "bg-warn-bg text-warn-text"],
  confirmed: ["Confirmed", "bg-moss-600 text-parchment-50"],
  waitlisted: ["Waitlist", "bg-parchment-300 text-ink-900"],
  attended: ["Attended", "bg-ink-700 text-parchment-50"],
  no_show: ["No-show", "bg-blood-600/15 text-blood-600"],
  withdrawn: ["Withdrawn", "bg-parchment-200 text-ink-500"],
  rejected: ["Not accepted", "bg-parchment-200 text-ink-500"],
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
