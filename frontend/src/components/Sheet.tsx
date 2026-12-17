import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useSheetProviders } from "../lib/queries";
import { useQuery } from "@tanstack/react-query";
import type {
  Campaign,
  Character,
  SheetChange,
  SheetHistoryEntry,
  SheetImport,
  SheetRefreshResult,
  SheetReport,
  SheetSection,
  SheetSnapshot,
} from "../lib/types";
import { ErrorText } from "./ui";

const ABILITIES = ["str", "dex", "con", "int", "wis", "cha"] as const;

export const abilityMod = (score: number) => Math.floor((score - 10) / 2);
const signed = (n: number) => (n >= 0 ? `+${n}` : `${n}`);

/** Compact stat block for an imported sheet. Parts the owner hid from this viewer are simply absent. */
export function SheetBlock({ sheet, syncedAt, marchesLevel }: { sheet: SheetSnapshot; syncedAt: string | null; marchesLevel?: number }) {
  const [open, setOpen] = useState(false);
  const { abilities, currencies, magic_items: items, spells, feats } = sheet;
  const coins = currencies ? (["pp", "gp", "ep", "sp", "cp"] as const).filter((k) => currencies[k]) : [];
  const lists = [items, spells, feats].filter((l) => l !== undefined);
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">Sheet</h2>
        <span className="text-xs text-ink-500">
          From {sheet.provider === "dndbeyond" ? "D&D Beyond" : sheet.provider}
          {syncedAt && `, read ${new Date(syncedAt).toLocaleDateString()}`}
        </span>
      </div>
      {abilities && Object.keys(abilities).length === 6 && (
        <dl className="grid grid-cols-6 gap-1 text-center">
          {ABILITIES.map((a) => (
            <div key={a} className="rounded bg-parchment-200 py-1">
              <dt className="text-xs font-semibold text-ink-500 uppercase">{a}</dt>
              <dd className="text-lg font-bold">{abilities[a]}</dd>
              <dd className="text-xs text-ink-700">{signed(abilityMod(abilities[a] ?? 10))}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {sheet.ac != null && (
          <span title={sheet.ac_estimated ? "Worked out from equipped armour; check the sheet" : undefined}>
            <b>AC</b> {sheet.ac}
            {sheet.ac_estimated && "*"}
          </span>
        )}
        {sheet.hp_max != null && (
          <span>
            <b>HP</b> {sheet.hp_max}
          </span>
        )}
        {sheet.speed != null && (
          <span>
            <b>Speed</b> {sheet.speed} ft
          </span>
        )}
        <span>
          <b>Sheet level</b> {sheet.level}
          {marchesLevel !== undefined && marchesLevel !== sheet.level && (
            <span className="text-warn-text" title="Marches levels come from rewards; the sheet may be ahead or behind">
              {" "}
              (Marches says {marchesLevel})
            </span>
          )}
        </span>
        {currencies && coins.length > 0 && (
          <span>
            <b>Coin</b> {coins.map((k) => `${currencies[k]} ${k}`).join(", ")}
          </span>
        )}
      </p>
      {lists.some((l) => l && l.length > 0) && (
        <button className="text-sm text-moss-700 underline" onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"} {[items && "magic items", feats && "feats", spells && "spells"].filter(Boolean).join(", ")}
        </button>
      )}
      {open && (
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          {items && (
            <List title={`Magic items (${items.length})`}>
              {items.map((m, i) => (
                <li key={i}>
                  {m.name}
                  <span className="text-ink-500">
                    {m.rarity && ` · ${m.rarity}`}
                    {m.attuned && " · attuned"}
                    {m.homebrew && " · homebrew"}
                  </span>
                </li>
              ))}
            </List>
          )}
          {feats && (
            <List title={`Feats (${feats.length})`}>
              {feats.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </List>
          )}
          {spells && (
            <List title={`Spells (${spells.length})`}>
              {spells.map((x) => (
                <li key={x.name}>
                  {x.name} <span className="text-ink-500">{x.level === 0 ? "cantrip" : `L${x.level}`}</span>
                </li>
              ))}
            </List>
          )}
        </div>
      )}
    </section>
  );
}

const SECTIONS: { key: SheetSection; label: string }[] = [
  { key: "abilities", label: "Ability scores" },
  { key: "combat", label: "AC, HP and speed" },
  { key: "coin", label: "Coin on the sheet" },
  { key: "magic_items", label: "Magic items" },
  { key: "spells", label: "Spells" },
  { key: "feats", label: "Feats" },
  { key: "biography", label: "Biography" },
  { key: "inventory", label: "Inventory" },
];

/** Owner (or DM): choose what other players can see. DMs always see everything. */
export function SectionPrivacy({ ch }: { ch: Character }) {
  const save = useAction(
    (hidden: SheetSection[]) => api.patch(`/characters/${ch.id}`, { hidden_sections: hidden }),
    [["characters"]],
  );
  const hidden = new Set(ch.hidden_sections);
  const toggle = (k: SheetSection) => {
    const next = new Set(hidden);
    if (next.has(k)) next.delete(k);
    else next.add(k);
    save.mutate([...next]);
  };
  const keys = SECTIONS.filter((x) => x.key === "biography" || x.key === "inventory" || ch.sheet);
  return (
    <details className="card text-sm">
      <summary className="cursor-pointer font-semibold">
        What other players see{hidden.size > 0 && <span className="font-normal text-ink-500"> · {hidden.size} hidden</span>}
      </summary>
      <p className="mt-2 text-xs text-ink-500">Untick anything you want to keep to yourself. DMs always see everything.</p>
      <div className="mt-2 grid gap-1 sm:grid-cols-2">
        {keys.map((x) => (
          <label key={x.key} className="flex items-center gap-2">
            <input type="checkbox" checked={!hidden.has(x.key)} disabled={save.isPending} onChange={() => toggle(x.key)} />
            {x.label}
          </label>
        ))}
      </div>
      <ErrorText error={save.error} />
    </details>
  );
}

function List({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="text-xs font-semibold text-ink-500 uppercase">{title}</h3>
      <ul className="space-y-0.5">{children}</ul>
    </div>
  );
}

/** What the DM should look at before approving an imported character. */
export function SheetReportPanel({ report }: { report: SheetReport }) {
  const flags: { text: string; warn: boolean }[] = [];
  if (report.duplicates.length)
    flags.push({ text: `Same sheet already in the campaign: ${report.duplicates.map((d) => d.name).join(", ")}`, warn: true });
  flags.push({
    text: `Sheet level ${report.level}, campaign start level ${report.campaign_start_level}`,
    warn: report.level_above_start,
  });
  flags.push({
    text: `${report.gold.toLocaleString()} gp of coin on the sheet, campaign start ${report.campaign_start_gold.toLocaleString()} gp`,
    warn: report.gold_above_start,
  });
  if (report.magic_items) flags.push({ text: `${report.magic_items} magic item${report.magic_items > 1 ? "s" : ""}`, warn: true });
  if (report.homebrew.length)
    flags.push({ text: `Homebrew: ${report.homebrew.map((h) => `${h.name} (${h.kind})`).join(", ")}`, warn: true });
  if (report.player_supplied) flags.push({ text: "Pasted by the player, not read from D&D Beyond directly", warn: true });
  report.warnings.forEach((w) => flags.push({ text: w, warn: false }));
  return (
    <section className="card space-y-1 text-sm">
      <h2 className="font-semibold">Import report</h2>
      <ul className="space-y-0.5">
        {flags.map((f, i) => (
          <li key={i} className={f.warn ? "text-warn-text" : "text-ink-700"}>
            {f.warn ? "⚠ " : "· "}
            {f.text}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Read pasted sheet JSON. Copying the whole page in a browser's JSON viewer can bring text from around
 * it (Chrome's "Pretty-print" box, Firefox's tab names), so read from the first "{" to the last "}". */
export function parseSheetJson(text: string): Record<string, unknown> {
  const start = text.indexOf("{");
  const end = text.lastIndexOf("}");
  if (start < 0 || end <= start) throw new SyntaxError("no JSON object");
  return JSON.parse(text.slice(start, end + 1));
}

/** Read a D&D Beyond sheet by link (or pasted JSON) and hand the result to the character form. */
export function SheetImportBox({ campaign, onImported }: { campaign: Campaign; onImported: (i: SheetImport) => void }) {
  const ddb = useSheetProviders().data?.find((p) => p.key === "dndbeyond");
  const linkOk = ddb?.link_import ?? true;
  const [url, setUrl] = useState("");
  const [paste, setPaste] = useState("");
  const [mode, setMode] = useState<"link" | "paste">("link");
  const [done, setDone] = useState<SheetImport | null>(null);
  const run = useAction(async () => {
    let body: Record<string, unknown>;
    if (mode === "link" && linkOk) body = { provider: "dndbeyond", url: url.trim() };
    else {
      try {
        body = { provider: "dndbeyond", data: parseSheetJson(paste) };
      } catch {
        throw new Error("That isn't valid JSON. Copy the whole page.");
      }
    }
    return api.post<SheetImport>(`/campaigns/${campaign.id}/sheet-imports`, body);
  }, []);
  const go = () =>
    run.mutate(undefined, {
      onSuccess: (r) => {
        setDone(r as SheetImport);
        onImported(r as SheetImport);
      },
    });
  const showPaste = mode === "paste" || !linkOk;
  const id = url.match(/characters\/(\d+)/)?.[1];

  return (
    <div className="card space-y-2">
      <h2 className="font-semibold">Import from D&D Beyond</h2>
      {!showPaste ? (
        <>
          <p className="text-xs text-ink-500">
            Paste your character's link. The sheet must be set to Public (in D&D Beyond: Manage, Character Settings,
            Character Privacy).
          </p>
          <div className="flex gap-2">
            <input
              className="input flex-1"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://www.dndbeyond.com/characters/12345678"
            />
            <button className="btn btn-primary" disabled={!url.trim() || run.isPending} onClick={go}>
              {run.isPending ? "Reading…" : "Import"}
            </button>
          </div>
          <button className="text-xs text-moss-700 underline" onClick={() => setMode("paste")}>
            Link not working? Paste the sheet's data instead
          </button>
        </>
      ) : (
        <>
          <p className="text-xs text-ink-500">
            {!linkOk && "Importing by link is switched off on this server. "}
            With the sheet set to Public, open{" "}
            <code className="break-all">
              https://character-service.dndbeyond.com/character/v5/character/{id ?? "YOUR-CHARACTER-NUMBER"}
            </code>{" "}
            in your browser (in Firefox, choose Raw Data first), select everything on the page, copy it, and paste it here. The DM will see that it was pasted.
          </p>
          <textarea className="input min-h-24 font-mono text-xs" value={paste} onChange={(e) => setPaste(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn btn-primary" disabled={!paste.trim() || run.isPending} onClick={go}>
              {run.isPending ? "Reading…" : "Import"}
            </button>
            {linkOk && (
              <button className="btn" onClick={() => setMode("link")}>
                Use a link instead
              </button>
            )}
          </div>
        </>
      )}
      <ErrorText error={run.error} />
      {done && !run.isPending && (
        <p className="text-sm text-moss-700">
          Read {done.snapshot.name}, level {done.snapshot.level}. The form below is filled in; check it, then submit.
          {done.report.duplicates.length > 0 && (
            <span className="block text-warn-text">This sheet is already in the campaign as {done.report.duplicates[0].name}.</span>
          )}
        </p>
      )}
    </div>
  );
}

const showValue = (v: SheetChange["old"]) => (v === null || v === undefined ? "—" : Array.isArray(v) ? v.join(", ") : String(v));

function ChangeList({ changes }: { changes: SheetChange[] }) {
  return (
    <ul className="space-y-0.5 text-sm">
      {changes.map((x) => (
        <li key={x.field}>
          <span className="font-medium">{x.label}:</span>{" "}
          {x.old === null ? (
            showValue(x.new)
          ) : x.new === null ? (
            <s className="text-ink-500">{showValue(x.old)}</s>
          ) : (
            <>
              {showValue(x.old)} → <b>{showValue(x.new)}</b>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Owner or DM: read the sheet again (or link one to a hand-made character). */
export function SheetRefresh({ ch }: { ch: Character }) {
  const linked = !!ch.sheet_provider;
  const [url, setUrl] = useState("");
  const [paste, setPaste] = useState("");
  const [usePaste, setUsePaste] = useState(false);
  const [result, setResult] = useState<SheetRefreshResult | null>(null);
  const run = useAction(async () => {
    let body: Record<string, unknown> = {};
    if (usePaste) {
      try {
        body = { data: parseSheetJson(paste) };
      } catch {
        throw new Error("That isn't valid JSON. Copy the whole page.");
      }
    } else if (!linked) body = { url: url.trim() };
    return api.post<SheetRefreshResult>(`/characters/${ch.id}/sheet-refresh`, body);
  }, [["characters"], ["sheet-history", ch.id]]);
  const go = () => run.mutate(undefined, { onSuccess: (r) => setResult(r as SheetRefreshResult) });

  return (
    <div className="space-y-2 text-sm">
      {!linked && !usePaste && (
        <div className="flex gap-2">
          <input
            className="input flex-1"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="Link a D&D Beyond sheet: https://www.dndbeyond.com/characters/…"
          />
          <button className="btn" disabled={!url.trim() || run.isPending} onClick={go}>
            {run.isPending ? "Reading…" : "Link sheet"}
          </button>
        </div>
      )}
      {linked && !usePaste && (
        <button className="btn" disabled={run.isPending} onClick={go}>
          {run.isPending ? "Reading…" : "Refresh from D&D Beyond"}
        </button>
      )}
      {usePaste && (
        <>
          <textarea
            className="input min-h-20 font-mono text-xs"
            placeholder="Paste the sheet's JSON"
            value={paste}
            onChange={(e) => setPaste(e.target.value)}
          />
          <button className="btn" disabled={!paste.trim() || run.isPending} onClick={go}>
            {run.isPending ? "Reading…" : "Use pasted sheet"}
          </button>
        </>
      )}
      <button className="ml-2 text-xs text-moss-700 underline" onClick={() => setUsePaste(!usePaste)}>
        {usePaste ? "Use the link instead" : "Paste the sheet's data instead"}
      </button>
      <ErrorText error={run.error} />
      {result && !run.isPending && (
        <div className="rounded bg-parchment-200 p-2">
          {result.result === "unchanged" && <p>Nothing has changed since the last read.</p>}
          {result.applied.length > 0 && (
            <>
              <p className="font-medium">Updated:</p>
              <ChangeList changes={result.applied} />
            </>
          )}
          {result.pending.length > 0 && (
            <>
              <p className="mt-1 font-medium text-warn-text">Waiting for a DM:</p>
              <ChangeList changes={result.pending} />
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** Sheet changes waiting for a DM. DMs accept or turn them down; the owner sees what's waiting. */
export function SheetReviewPanel({ ch, isDm }: { ch: Character; isDm: boolean }) {
  const [note, setNote] = useState("");
  const review = useAction(
    (decision: "approve" | "reject") => api.post(`/sheet-imports/${ch.sheet_review!.import_id}/review`, { decision, note }),
    [["characters"], ["sheet-history", ch.id]],
  );
  const r = ch.sheet_review;
  if (!r) return null;
  return (
    <section className="card space-y-2 border-warn-text/60">
      <h2 className="font-semibold">Sheet changes waiting for a DM</h2>
      <p className="text-xs text-ink-500">
        Read by {r.by} on {new Date(r.requested_at).toLocaleDateString()}
        {r.player_supplied && ", pasted rather than read from D&D Beyond"}. Other changes (HP, scores, spells) are already
        shown.
      </p>
      <ChangeList changes={r.changes} />
      {isDm && (
        <>
          <input className="input" placeholder="Note to the player (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn btn-primary" onClick={() => review.mutate("approve")}>
              Accept changes
            </button>
            <button className="btn btn-danger" onClick={() => review.mutate("reject")}>
              Turn down
            </button>
          </div>
          <p className="text-xs text-ink-500">Accepting doesn't change Marches levels; those still come from rewards.</p>
        </>
      )}
      <ErrorText error={review.error} />
    </section>
  );
}

const STATUS_LABEL: Record<SheetHistoryEntry["status"], string> = {
  preview: "Read",
  applied: "Applied",
  review: "Waiting for a DM",
  rejected: "Turned down",
  superseded: "Replaced by a newer read",
  failed: "Failed",
};

export function SheetHistory({ ch }: { ch: Character }) {
  const [open, setOpen] = useState(false);
  const hist = useQuery({
    queryKey: ["sheet-history", ch.id],
    queryFn: () => api.get<SheetHistoryEntry[]>(`/characters/${ch.id}/sheet-imports`),
    enabled: open,
  });
  return (
    <details className="text-sm" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="cursor-pointer text-moss-700">Sheet history</summary>
      <ul className="mt-2 space-y-2">
        {(hist.data ?? []).map((h) => (
          <li key={h.id}>
            <span className="text-ink-500">{new Date(h.created_at).toLocaleString()}</span> · {STATUS_LABEL[h.status]}
            {h.by && ` · ${h.by}`}
            {h.method === "paste" && " · pasted"}
            {h.error && <span className="block text-blood-600">{h.error}</span>}
            {h.changes.length > 0 && <ChangeList changes={h.changes} />}
          </li>
        ))}
        {hist.data?.length === 0 && <li className="text-ink-500">No reads yet.</li>}
      </ul>
    </details>
  );
}
