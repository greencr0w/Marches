import { useState } from "react";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { ErrorText } from "./ui";

type Row = { action: "create" | "skip"; note?: string } & Record<
  string,
  unknown
>;
interface ImportReport {
  applied: boolean;
  counts: Record<
    "characters" | "adventures" | "rewards" | "pages",
    Partial<Record<"create" | "skip", number>>
  >;
  characters: Row[];
  adventures: Row[];
  rewards: Row[];
  pages: Row[];
  skipped_files: { file: string; reason: string }[];
  warnings: string[];
}

const SECTIONS = [
  ["characters", "Characters", "name"],
  ["adventures", "Adventures", "title"],
  ["rewards", "Reward history", "character"],
  ["pages", "Wiki pages", "title"],
] as const;

/** Admin: bring a westmarches.games export over. Always previews first; nothing is saved until "Import". */
export function ImportPanel({ cid }: { cid: string }) {
  const [files, setFiles] = useState<File[]>([]);
  const [visibility, setVisibility] = useState<"dm" | "players" | "draft">(
    "dm",
  );
  const [report, setReport] = useState<ImportReport | null>(null);
  const send = (apply: boolean) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("apply", String(apply));
    fd.append("visibility", visibility);
    return api.post<ImportReport>(`/campaigns/${cid}/import/westmarches`, fd);
  };
  const preview = useAction(() => send(false), []);
  const run = useAction(
    () => send(true),
    [["characters"], ["adventures"], ["wiki"], ["ledger"]],
  );
  const go = (apply: boolean) =>
    (apply ? run : preview).mutate(undefined, {
      onSuccess: (r) => setReport(r as ImportReport),
    });

  return (
    <section className="card space-y-3">
      <h2 className="text-xl">Import from westmarches.games</h2>
      <p className="text-sm text-ink-500">
        Upload the zip from <em>Settings → Advanced → Export Community</em>, or
        its CSV and Markdown files. Characters, adventures, reward history and
        wiki pages come across. Anything already here (same character name, page
        title, or adventure on the same day) is skipped, so it is safe to run
        again. You will see a preview before anything is saved.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input
          type="file"
          multiple
          accept=".zip,.csv,.tsv,.md,.markdown"
          aria-label="Export files"
          onChange={(e) => {
            setFiles([...(e.target.files ?? [])]);
            setReport(null);
          }}
        />
        <label className="flex min-w-0 max-w-full flex-wrap items-center gap-1">
          Pages with no visibility marker
          <select
            className="input w-auto max-w-full"
            value={visibility}
            onChange={(e) => setVisibility(e.target.value as typeof visibility)}
          >
            <option value="dm">
              DMs only (safest: the export includes GM-only pages)
            </option>
            <option value="players">Everyone</option>
            <option value="draft">Drafts</option>
          </select>
        </label>
      </div>
      <div className="flex gap-2">
        <button
          className="btn"
          disabled={!files.length || preview.isPending}
          onClick={() => go(false)}
        >
          {preview.isPending ? "Reading…" : "Preview"}
        </button>
        <button
          className="btn btn-primary"
          disabled={!report || report.applied || run.isPending}
          onClick={() =>
            window.confirm("Import everything listed as “new”?") && go(true)
          }
        >
          {run.isPending ? "Importing…" : "Import"}
        </button>
      </div>
      <ErrorText error={preview.error ?? run.error} />
      {report && <ReportView r={report} />}
    </section>
  );
}

function ReportView({ r }: { r: ImportReport }) {
  return (
    <div className="space-y-2 text-sm">
      <p
        className={r.applied ? "font-semibold text-moss-700" : "font-semibold"}
      >
        {r.applied ? "Imported." : "Preview: nothing has been saved yet."} New:{" "}
        {SECTIONS.map(
          ([k, label]) => `${label.toLowerCase()} ${r.counts[k].create ?? 0}`,
        ).join(" · ")}
        .
      </p>
      {SECTIONS.map(([k, label, nameKey]) =>
        r[k].length ? (
          <details key={k} open={!r.applied && r[k].length <= 12}>
            <summary className="cursor-pointer font-medium">
              {label}: {r.counts[k].create ?? 0} new
              {r.counts[k].skip ? `, ${r.counts[k].skip} skipped` : ""}
            </summary>
            <ul className="mt-1 space-y-0.5 pl-4">
              {r[k].map((row, i) => (
                <li key={i}>
                  <span
                    className={`badge mr-1 ${row.action === "create" ? "bg-moss-600 text-parchment-50" : "bg-parchment-200"}`}
                  >
                    {row.action === "create" ? "new" : "skip"}
                  </span>
                  {String(row[nameKey] ?? "")}
                  {k === "pages" && row.visibility ? (
                    <span className="text-ink-500">
                      {" "}
                      ·{" "}
                      {row.visibility === "dm"
                        ? "DMs only"
                        : row.visibility === "players"
                          ? "everyone"
                          : "draft"}
                    </span>
                  ) : null}
                  {k === "adventures" && row.state ? (
                    <span className="text-ink-500">
                      {" "}
                      · {String(row.state)}
                      {row.attended ? `, ${row.attended} attended` : ""}
                    </span>
                  ) : null}
                  {row.note ? (
                    <span className="text-ink-500"> · {row.note}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </details>
        ) : null,
      )}
      {r.warnings.length > 0 && (
        <details open>
          <summary className="cursor-pointer font-medium text-warn-text">
            {r.warnings.length} warning(s)
          </summary>
          <ul className="list-disc pl-6">
            {r.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </details>
      )}
      {r.skipped_files.length > 0 && (
        <details>
          <summary className="cursor-pointer font-medium">
            {r.skipped_files.length} file(s) not imported
          </summary>
          <ul className="list-disc pl-6">
            {r.skipped_files.map((f) => (
              <li key={f.file}>
                {f.file}: {f.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
