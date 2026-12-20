import { useState } from "react";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { ErrorText } from "./ui";

type Action = "create" | "update" | "skip" | "error";
type Row = {
  name: string;
  action: Action;
  note: string;
  source: string;
  lines?: number;
};
type Section = "currencies" | "items" | "shops" | "stock" | "loot_tables";
interface MarketReport extends Record<Section, Row[]> {
  applied: boolean;
  counts: Record<Section, Partial<Record<Action, number>>>;
  files: { file: string; kind: string; rows: number }[];
  skipped_files: { file: string; reason: string }[];
  warnings: string[];
}

const SECTIONS: [Section, string][] = [
  ["currencies", "Currencies"],
  ["items", "Items"],
  ["shops", "Shops"],
  ["stock", "Shop stock"],
  ["loot_tables", "Loot tables"],
];
const BADGE: Record<Action, [string, string]> = {
  create: ["new", "bg-moss-600 text-parchment-50"],
  update: ["update", "bg-ink-700 text-parchment-50"],
  skip: ["skip", "bg-parchment-200"],
  error: ["problem", "bg-warn-text text-parchment-50"],
};
const GUIDE =
  "https://github.com/greencr0w/marches/blob/main/docs/market-import.md";

/** DM: load a whole catalogue, shops and loot tables from spreadsheets or JSON. Always previews first. */
export function MarketImport({
  cid,
  isAdmin,
}: {
  cid: string;
  isAdmin: boolean;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [onExisting, setOnExisting] = useState<"skip" | "update">("skip");
  const [report, setReport] = useState<MarketReport | null>(null);
  const send = (apply: boolean) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("apply", String(apply));
    fd.append("on_existing", onExisting);
    return api.post<MarketReport>(`/campaigns/${cid}/import/market`, fd);
  };
  const preview = useAction(() => send(false), []);
  const run = useAction(
    () => send(true),
    [
      ["items", cid],
      ["shops", cid],
      ["loot-tables", cid],
      ["currencies", cid],
    ],
  );
  const go = (apply: boolean) =>
    (apply ? run : preview).mutate(undefined, {
      onSuccess: (r) => setReport(r as MarketReport),
    });
  const changes = report
    ? SECTIONS.reduce(
        (n, [k]) =>
          n + (report.counts[k].create ?? 0) + (report.counts[k].update ?? 0),
        0,
      )
    : 0;

  return (
    <div className="space-y-4">
      <section className="card space-y-3">
        <h2 className="text-lg font-semibold">Import market content</h2>
        <p className="text-sm text-ink-500">
          Load items, shops, what they stock, loot tables and extra currencies
          in bulk. Upload CSV files, an Excel workbook (one sheet per kind), a
          JSON file, or a zip of any of these. Things are matched by name, so
          running the same file again won't make duplicates. You see a preview
          before anything is saved.{" "}
          <a
            className="underline"
            href={GUIDE}
            target="_blank"
            rel="noreferrer"
          >
            Format guide
          </a>
        </p>
        <div className="flex flex-wrap gap-2 text-sm">
          <a
            className="btn"
            href="/api/import/market/template?format=csv"
            download
          >
            Template (CSV zip)
          </a>
          <a
            className="btn"
            href="/api/import/market/template?format=json"
            download
          >
            Template (JSON)
          </a>
          <a
            className="btn"
            href={`/api/campaigns/${cid}/market/export?format=csv`}
            download
            title="Everything in this campaign's market, in the import format"
          >
            Export this market (CSV)
          </a>
          <a
            className="btn"
            href={`/api/campaigns/${cid}/market/export?format=json`}
            download
          >
            Export (JSON)
          </a>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <input
            type="file"
            multiple
            accept=".zip,.csv,.tsv,.txt,.json,.xlsx"
            aria-label="Market files"
            onChange={(e) => {
              setFiles([...(e.target.files ?? [])]);
              setReport(null);
            }}
          />
          <label className="flex items-center gap-1">
            When a name already exists
            <select
              className="input w-auto"
              value={onExisting}
              onChange={(e) => {
                setOnExisting(e.target.value as typeof onExisting);
                setReport(null);
              }}
            >
              <option value="skip">leave it as it is</option>
              <option value="update">
                update it from the file (blank cells keep the current value)
              </option>
            </select>
          </label>
        </div>
        {!isAdmin && (
          <p className="text-xs text-ink-500">
            Only campaign admins can add currencies; other rows import as
            normal.
          </p>
        )}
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
            disabled={!report || report.applied || !changes || run.isPending}
            onClick={() =>
              window.confirm(
                `Save ${changes} change(s)? Rows marked “problem” are left out.`,
              ) && go(true)
            }
          >
            {run.isPending ? "Importing…" : "Import"}
          </button>
        </div>
        <ErrorText error={preview.error ?? run.error} />
      </section>
      {report && <MarketReportView r={report} />}
    </div>
  );
}

function summary(c: Partial<Record<Action, number>>) {
  return (["create", "update", "skip", "error"] as Action[])
    .filter((a) => c[a])
    .map(
      (a) =>
        `${c[a]} ${a === "create" ? "new" : a === "update" ? "updated" : a === "skip" ? "skipped" : "with problems"}`,
    )
    .join(", ");
}

function MarketReportView({ r }: { r: MarketReport }) {
  const [onlyProblems, setOnlyProblems] = useState(false);
  const problems = SECTIONS.reduce((n, [k]) => n + (r.counts[k].error ?? 0), 0);
  return (
    <section className="card space-y-2 text-sm">
      <p
        className={r.applied ? "font-semibold text-moss-700" : "font-semibold"}
      >
        {r.applied ? "Imported." : "Preview: nothing has been saved yet."}{" "}
        {SECTIONS.filter(([k]) => r[k].length)
          .map(([k, label]) => `${label}: ${summary(r.counts[k])}`)
          .join(" · ")}
      </p>
      {r.files.length > 0 && (
        <p className="text-ink-500">
          Read{" "}
          {r.files
            .map((f) => `${f.file} (${f.rows} ${f.kind.replace("_", " ")})`)
            .join(", ")}
          .
        </p>
      )}
      {problems > 0 && (
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={onlyProblems}
            onChange={(e) => setOnlyProblems(e.target.checked)}
          />{" "}
          Show only the {problems} row(s) with problems
        </label>
      )}
      {SECTIONS.map(([k, label]) => {
        const rows = r[k].filter(
          (row) => !onlyProblems || row.action === "error",
        );
        if (!rows.length) return null;
        return (
          <details
            key={k}
            open={!r.applied && (rows.length <= 15 || onlyProblems)}
          >
            <summary className="cursor-pointer font-medium">
              {label}: {summary(r.counts[k])}
            </summary>
            <ul className="mt-1 max-h-96 space-y-0.5 overflow-y-auto pl-4">
              {rows.slice(0, 2000).map((row, i) => (
                <li key={i}>
                  <span className={`badge mr-1 ${BADGE[row.action][1]}`}>
                    {BADGE[row.action][0]}
                  </span>
                  {row.name}
                  {row.lines !== undefined && (
                    <span className="text-ink-500"> · {row.lines} line(s)</span>
                  )}
                  {row.note && (
                    <span className="text-ink-500"> · {row.note}</span>
                  )}
                  {row.action === "error" && row.source && (
                    <span className="text-xs text-ink-500">
                      {" "}
                      ({row.source})
                    </span>
                  )}
                </li>
              ))}
              {rows.length > 2000 && (
                <li className="text-ink-500">…and {rows.length - 2000} more</li>
              )}
            </ul>
          </details>
        );
      })}
      {r.warnings.length > 0 && (
        <details open={!r.applied}>
          <summary className="cursor-pointer font-medium text-warn-text">
            {r.warnings.length} note(s)
          </summary>
          <ul className="list-disc pl-6">
            {r.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </details>
      )}
      {r.skipped_files.length > 0 && (
        <details open>
          <summary className="cursor-pointer font-medium">
            {r.skipped_files.length} file(s) or sheet(s) not read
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
    </section>
  );
}
