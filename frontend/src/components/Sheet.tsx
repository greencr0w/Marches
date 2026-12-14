import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useSheetProviders } from "../lib/queries";
import type { Campaign, SheetImport, SheetReport, SheetSnapshot } from "../lib/types";
import { ErrorText } from "./ui";

const ABILITIES = ["str", "dex", "con", "int", "wis", "cha"] as const;

export const abilityMod = (score: number) => Math.floor((score - 10) / 2);
const signed = (n: number) => (n >= 0 ? `+${n}` : `${n}`);

/** Compact stat block for an imported sheet. */
export function SheetBlock({ sheet, syncedAt }: { sheet: SheetSnapshot; syncedAt: string | null }) {
  const [open, setOpen] = useState(false);
  const coins = (["pp", "gp", "ep", "sp", "cp"] as const).filter((k) => sheet.currencies[k]);
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold">Sheet</h2>
        <span className="text-xs text-ink-500">
          From {sheet.provider === "dndbeyond" ? "D&D Beyond" : sheet.provider}
          {syncedAt && `, read ${new Date(syncedAt).toLocaleDateString()}`}
        </span>
      </div>
      {Object.keys(sheet.abilities).length === 6 && (
        <dl className="grid grid-cols-6 gap-1 text-center">
          {ABILITIES.map((a) => (
            <div key={a} className="rounded bg-parchment-200 py-1">
              <dt className="text-xs font-semibold text-ink-500 uppercase">{a}</dt>
              <dd className="text-lg font-bold">{sheet.abilities[a]}</dd>
              <dd className="text-xs text-ink-700">{signed(abilityMod(sheet.abilities[a] ?? 10))}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {sheet.ac !== null && (
          <span title={sheet.ac_estimated ? "Worked out from equipped armour; check the sheet" : undefined}>
            <b>AC</b> {sheet.ac}
            {sheet.ac_estimated && "*"}
          </span>
        )}
        {sheet.hp_max !== null && (
          <span>
            <b>HP</b> {sheet.hp_max}
          </span>
        )}
        {sheet.speed !== null && (
          <span>
            <b>Speed</b> {sheet.speed} ft
          </span>
        )}
        <span>
          <b>Sheet level</b> {sheet.level}
        </span>
        {coins.length > 0 && (
          <span>
            <b>Coin</b> {coins.map((k) => `${sheet.currencies[k]} ${k}`).join(", ")}
          </span>
        )}
      </p>
      {(sheet.magic_items.length > 0 || sheet.spells.length > 0 || sheet.feats.length > 0) && (
        <button className="text-sm text-moss-700 underline" onClick={() => setOpen(!open)}>
          {open ? "Hide" : "Show"} magic items, feats and spells
        </button>
      )}
      {open && (
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <List title={`Magic items (${sheet.magic_items.length})`}>
            {sheet.magic_items.map((m, i) => (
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
          <List title={`Feats (${sheet.feats.length})`}>
            {sheet.feats.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </List>
          <List title={`Spells (${sheet.spells.length})`}>
            {sheet.spells.map((s) => (
              <li key={s.name}>
                {s.name} <span className="text-ink-500">{s.level === 0 ? "cantrip" : `L${s.level}`}</span>
              </li>
            ))}
          </List>
        </div>
      )}
    </section>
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
        body = { provider: "dndbeyond", data: JSON.parse(paste) };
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
