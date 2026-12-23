const viewerTz = Intl.DateTimeFormat().resolvedOptions().timeZone;

export function fmtDateTime(iso: string | null, tz?: string) {
  if (!iso) return "Date to be decided";
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz,
  }).format(new Date(iso));
}

export function fmtTime(iso: string, tz?: string) {
  return new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", timeZone: tz, timeZoneName: "short" }).format(
    new Date(iso),
  );
}

/** "Sat 20 Dec, 19:30 (London) · 20:30 your time" when the viewer's zone differs. */
export function sessionTime(iso: string | null, campaignTz: string) {
  if (!iso) return "Date to be decided";
  const main = `${fmtDateTime(iso, campaignTz)} ${campaignTz === "UTC" ? "UTC" : `(${campaignTz.split("/").pop()?.replace("_", " ")})`}`;
  if (campaignTz === viewerTz) return main;
  return `${main} · ${fmtTime(iso)} your time`;
}

export function relative(iso: string) {
  const days = Math.round((new Date(iso).getTime() - Date.now()) / 86_400_000);
  return new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(days, "day");
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A date-only value ("2026-12-11") in the reader's own style; noon keeps it on the right day everywhere. */
export const fmtDay = (d: string) =>
  new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "long", year: "numeric" });
