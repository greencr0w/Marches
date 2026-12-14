import type { ReactNode } from "react";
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
    submitted: "bg-amber-200 text-amber-900",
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
  return <p className="py-6 text-center text-sm text-ink-500 italic">{children}</p>;
}
