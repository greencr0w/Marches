import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useRequestId, useSheetProviders } from "../lib/queries";
import { useQuery } from "@tanstack/react-query";
import type {
  Campaign,
  Character,
  SheetChange,
  SheetHistoryEntry,
  SheetGearView,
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

const SAVE_LABEL = { str: "Str", dex: "Dex", con: "Con", int: "Int", wis: "Wis", cha: "Cha" } as const;
const PROF_MARK = { half: "½", proficient: "●", expertise: "◆" } as const;
const PROF_TITLE = { half: "Half proficiency", proficient: "Proficient", expertise: "Expertise" } as const;
const ordinal = (n: number) => `${n}${n === 1 ? "st" : n === 2 ? "nd" : n === 3 ? "rd" : "th"}`;
/** Rules text stays on D&D Beyond: link to its search rather than copy descriptions. */
const ddbSearch = (name: string) => `https://www.dndbeyond.com/search?q=${encodeURIComponent(name)}`;

type Tab = "skills" | "gear" | "spells" | "features";

/** Stat block for an imported sheet. Parts the owner hid from this viewer are simply absent. */
export function SheetBlock({
  sheet,
  syncedAt,
  marchesLevel,
  charId,
  gearCheck = false,
}: {
  sheet: SheetSnapshot;
  syncedAt: string | null;
  marchesLevel?: number;
  charId?: string;
  /** Owner or DM: show the sheet's gear beside the Marches inventory. */
  gearCheck?: boolean;
}) {
  const [tab, setTab] = useState<Tab | null>(null);
  const { abilities, currencies, saves } = sheet;
  const coins = currencies ? (["pp", "gp", "ep", "sp", "cp"] as const).filter((k) => currencies[k]) : [];
  const est = "Worked out from the sheet's bonuses, as D&D Beyond doesn't store it; check unusual builds against the sheet";
  const gearCount = sheet.gear?.length ? sheet.gear.length : sheet.magic_items?.length;
  const tabs: { key: Tab; label: string; show: boolean }[] = [
    { key: "skills", label: "Skills and proficiencies", show: !!sheet.skills && Object.keys(sheet.skills).length > 0 },
    { key: "gear", label: `Gear${gearCount ? ` (${gearCount})` : ""}`, show: !!gearCount },
    { key: "spells", label: `Spells${sheet.spells?.length ? ` (${sheet.spells.length})` : ""}`, show: !!sheet.spells?.length },
    {
      key: "features",
      label: "Feats and features",
      show: !!(sheet.feats?.length || sheet.features?.length),
    },
  ];
  return (
    <section className="card space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl">Sheet</h2>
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
              {saves && saves[a] !== undefined && (
                <dd className="text-xs text-ink-500" title={`${SAVE_LABEL[a]} save${sheet.save_proficient?.includes(a) ? ", proficient" : ""}*`}>
                  save {signed(saves[a]!)}
                  {sheet.save_proficient?.includes(a) && " ●"}
                </dd>
              )}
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
        {sheet.initiative != null && (
          <span title={est}>
            <b>Initiative</b> {signed(sheet.initiative)}*
          </span>
        )}
        {sheet.proficiency_bonus != null && (
          <span>
            <b>Proficiency</b> {signed(sheet.proficiency_bonus)}
          </span>
        )}
        {sheet.passives?.perception != null && (
          <span title={est}>
            <b>Passive Perception</b> {sheet.passives.perception}*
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
      {tabs.some((t) => t.show) && (
        <div className="flex flex-wrap gap-2 text-sm" role="tablist">
          {tabs
            .filter((t) => t.show)
            .map((t) => (
              <button
                key={t.key}
                role="tab"
                aria-selected={tab === t.key}
                className={`rounded px-2 py-0.5 ${tab === t.key ? "bg-moss-700 text-parchment-50" : "bg-parchment-200 text-ink-700"}`}
                onClick={() => setTab(tab === t.key ? null : t.key)}
              >
                {t.label}
              </button>
            ))}
        </div>
      )}
      {tab === "skills" && <SkillsTab sheet={sheet} />}
      {tab === "gear" && <GearTab sheet={sheet} charId={gearCheck ? charId : undefined} />}
      {tab === "spells" && <SpellsTab sheet={sheet} />}
      {tab === "features" && <FeaturesTab sheet={sheet} />}
    </section>
  );
}

function SkillsTab({ sheet }: { sheet: SheetSnapshot }) {
  const skills = Object.entries(sheet.skills ?? {}).sort(([a], [b]) => a.localeCompare(b));
  const p = sheet.proficiencies ?? {};
  const senses = Object.entries(sheet.senses ?? {});
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <List title="Skills*">
        {skills.map(([name, bonus]) => {
          const kind = sheet.skill_prof?.[name];
          return (
            <li key={name} className="flex justify-between gap-2">
              <span>
                {name}
                {kind && (
                  <span className="text-moss-700" title={PROF_TITLE[kind]}>
                    {" "}
                    {PROF_MARK[kind]}
                  </span>
                )}
              </span>
              <span className="tabular-nums">{signed(bonus)}</span>
            </li>
          );
        })}
      </List>
      <div className="space-y-3">
        {sheet.passives && (
          <List title="Passive*">
            {(["perception", "investigation", "insight"] as const)
              .filter((k) => sheet.passives?.[k] != null)
              .map((k) => (
                <li key={k} className="capitalize">
                  {k} {sheet.passives![k]}
                </li>
              ))}
          </List>
        )}
        {senses.length > 0 && (
          <List title="Senses">
            {senses.map(([k, v]) => (
              <li key={k}>
                <span className="capitalize">{k}</span> {v} ft
              </li>
            ))}
          </List>
        )}
        {!!sheet.languages?.length && (
          <List title="Languages">
            <li>{sheet.languages.join(", ")}</li>
          </List>
        )}
        {(["armor", "weapons", "tools"] as const)
          .filter((k) => p[k]?.length)
          .map((k) => (
            <List key={k} title={k === "armor" ? "Armour" : k === "weapons" ? "Weapons" : "Tools and other"}>
              <li>{p[k]!.join(", ")}</li>
            </List>
          ))}
        <p className="text-xs text-ink-500">● proficient · ◆ expertise · ½ half. * Worked out from the sheet's bonuses; check odd ones on the sheet.</p>
      </div>
    </div>
  );
}

function GearTab({ sheet, charId }: { sheet: SheetSnapshot; charId?: string }) {
  if (!sheet.gear?.length) {
    // A sheet read before the full gear list was kept: magic items only.
    return (
      <List title="Magic items">
        {(sheet.magic_items ?? []).map((m, i) => (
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
    );
  }
  const groups = new Map<string, typeof sheet.gear>();
  for (const g of sheet.gear) groups.set(g.container, [...(groups.get(g.container) ?? []), g]);
  const order = ["", ...[...groups.keys()].filter((k) => k)];
  return (
    <div className="space-y-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        {order.map((container) => (
          <List key={container || "-"} title={container ? `In the ${container}` : "Carried"}>
            {groups.get(container)!.map((g, i) => (
              <li key={i}>
                {g.quantity > 1 && <span className="tabular-nums">{g.quantity} × </span>}
                {g.magic ? <b className="font-semibold">{g.name}</b> : g.name}
                <span className="text-ink-500">
                  {g.magic && g.rarity && ` · ${g.rarity}`}
                  {g.equipped && " · equipped"}
                  {g.attuned && " · attuned"}
                  {g.homebrew && " · homebrew"}
                </span>
              </li>
            ))}
          </List>
        ))}
      </div>
      {charId && <SheetGearCheck charId={charId} />}
    </div>
  );
}

/** Owner and DMs: where the sheet and the Marches inventory disagree, and (DMs) copying the gap across. */
function SheetGearCheck({ charId }: { charId: string }) {
  const view = useQuery({
    queryKey: ["characters", "sheet-gear", charId],
    queryFn: () => api.get<SheetGearView>(`/characters/${charId}/sheet-gear`),
    retry: false,
  });
  const [requestId, renew] = useRequestId();
  const copy = useAction(
    (names: string[] | null) => api.post(`/characters/${charId}/sheet-gear/copy`, { names, request_id: requestId }),
    [["characters"], ["items"]],
  );
  if (!view.data) return null;
  const short = view.data.lines.filter((l) => l.short > 0);
  const magicShort = short.filter((l) => l.magic);
  const run = (names: string[] | null) => copy.mutate(names, { onSuccess: renew });
  return (
    <div className="space-y-2 rounded border border-parchment-300 p-3">
      <h3 className="text-xs font-semibold text-ink-500 uppercase">Against the Marches inventory</h3>
      {short.length === 0 ? (
        <p className="text-ink-700">Marches already holds everything on the sheet.</p>
      ) : (
        <>
          <p className="text-ink-700">
            {short.length} line{short.length > 1 ? "s" : ""} on the sheet {short.length > 1 ? "aren't" : "isn't"} in Marches
            {magicShort.length > 0 && <span className="text-warn-text">, including {magicShort.length} magic</span>}.
            {view.data.copied_at && ` Gear was last copied across on ${new Date(view.data.copied_at).toLocaleDateString()}.`}
          </p>
          <ul className="max-h-60 space-y-0.5 overflow-auto">
            {short.map((l) => (
              <li key={l.name} className="flex flex-wrap items-baseline justify-between gap-2">
                <span className={l.magic ? "text-warn-text" : undefined}>
                  {l.short} × {l.name}
                  <span className="text-ink-500">
                    {l.held > 0 && ` (sheet ${l.sheet_quantity}, Marches ${l.held})`}
                    {!l.item_id && " · new to the catalogue"}
                  </span>
                </span>
                {view.data.can_copy && (
                  <button className="text-xs text-moss-700 underline" disabled={copy.isPending} onClick={() => run([l.name])}>
                    Copy
                  </button>
                )}
              </li>
            ))}
          </ul>
          {view.data.can_copy ? (
            <button className="btn btn-primary" disabled={copy.isPending} onClick={() => run(null)}>
              Copy all {short.length} into Marches
            </button>
          ) : (
            <p className="text-xs text-ink-500">A DM can copy these across. Marches' own inventory is what counts in the campaign.</p>
          )}
        </>
      )}
      <ErrorText error={copy.error ?? view.error} />
    </div>
  );
}

function SpellsTab({ sheet }: { sheet: SheetSnapshot }) {
  const spells = sheet.spells ?? [];
  const levels = [...new Set(spells.map((x) => x.level))].sort((a, b) => a - b);
  const slots = Object.entries(sheet.spell_slots ?? {});
  const pact = sheet.pact_slots;
  return (
    <div className="space-y-3 text-sm">
      {(slots.length > 0 || pact?.count) && (
        <p className="text-ink-700">
          <b>Slots</b> {slots.map(([lvl, n]) => `${ordinal(Number(lvl))} ×${n}`).join(", ")}
          {pact?.count ? `${slots.length ? " · " : ""}pact ${pact.count} × ${ordinal(pact.level ?? 1)}` : ""}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        {levels.map((lvl) => (
          <List key={lvl} title={lvl === 0 ? "Cantrips" : `${ordinal(lvl)} level`}>
            {spells
              .filter((x) => x.level === lvl)
              .map((x) => (
                <li key={x.name} className={x.prepared === false ? "text-ink-500" : undefined}>
                  <a href={ddbSearch(x.name)} target="_blank" rel="noreferrer" className="hover:underline">
                    {x.name}
                  </a>
                  <span className="text-ink-500">
                    {x.always && " ◆"}
                    {x.concentration && " · C"}
                    {x.ritual && " · R"}
                    {x.source && ` · ${x.source}`}
                    {x.prepared === false && lvl > 0 && " · not prepared"}
                  </span>
                </li>
              ))}
          </List>
        ))}
      </div>
      <p className="text-xs text-ink-500">◆ always prepared · C concentration · R ritual. Names open D&D Beyond for the full text.</p>
    </div>
  );
}

function FeaturesTab({ sheet }: { sheet: SheetSnapshot }) {
  const bySource = new Map<string, { name: string; level: number }[]>();
  for (const f of sheet.features ?? []) bySource.set(f.source, [...(bySource.get(f.source) ?? []), f]);
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-3">
      {!!sheet.feats?.length && (
        <List title={`Feats (${sheet.feats.length})`}>
          {sheet.feats.map((f) => (
            <li key={f}>
              <a href={ddbSearch(f)} target="_blank" rel="noreferrer" className="hover:underline">
                {f}
              </a>
            </li>
          ))}
        </List>
      )}
      {[...bySource.entries()].map(([source, list]) => (
        <List key={source} title={source || "Features"}>
          {list.map((f) => (
            <li key={f.name}>
              {f.name}
              {f.level > 1 && <span className="text-ink-500"> · level {f.level}</span>}
            </li>
          ))}
        </List>
      ))}
    </div>
  );
}

const SECTIONS: { key: SheetSection; label: string }[] = [
  { key: "abilities", label: "Ability scores" },
  { key: "combat", label: "AC, HP, speed and initiative" },
  { key: "skills", label: "Saves, skills, senses and languages" },
  { key: "coin", label: "Coin on the sheet" },
  { key: "magic_items", label: "Gear on the sheet" },
  { key: "spells", label: "Spells and slots" },
  { key: "feats", label: "Feats and features" },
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
      <h2 className="text-xl">Import report</h2>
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
      <h2 className="text-xl">Import from D&D Beyond</h2>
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
      <h2 className="text-xl">Sheet changes waiting for a DM</h2>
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
