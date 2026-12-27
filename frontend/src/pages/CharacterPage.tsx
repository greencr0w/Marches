import { LocationPicker } from "../components/Downtime";
import { HandoutsPanel } from "../components/Handouts";
import { CharacterReputationPanel } from "./FactionsPage";
import { useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { InventoryPanel } from "../components/Inventory";
import { RollsPanel } from "../components/Rolls";
import { LedgerPanel } from "../components/Ledger";
import { SectionPrivacy, SheetBlock, SheetHistory, SheetImportBox, SheetRefresh, SheetReportPanel, SheetReviewPanel } from "../components/Sheet";
import { CharStatusBadge, ErrorText, Portrait } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useAttributeDefs, useCharacter, useMe, useMembers, useRulesets } from "../lib/queries";
import type { AttrValue, AttributeDef, Campaign, Character, SheetImport } from "../lib/types";

export default function CharacterPage() {
  const c = useOutletContext<Campaign>();
  const { charId } = useParams();
  if (!charId) return <CharacterForm campaign={c} />;
  return <CharacterView campaign={c} id={charId} />;
}

function CharacterView({ campaign, id }: { campaign: Campaign; id: string }) {
  const ch = useCharacter(id);
  const defs = useAttributeDefs(campaign.id);
  const me = useMe().data!;
  const [editing, setEditing] = useState(false);
  if (ch.isError) return <div className="p-8">Character not found.</div>;
  if (!ch.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const x = ch.data;
  if (editing) return <CharacterForm campaign={campaign} existing={x} onDone={() => setEditing(false)} />;
  const isDm = campaign.my_role !== "player";

  return (
    <div className="page">
      <Link to={`/c/${campaign.id}/characters`} className="text-sm text-ink-500 hover:underline">
        ← All characters
      </Link>
      <section className="card flex flex-wrap items-center gap-5 p-5">
        <Portrait id={x.portrait_id} name={x.name} cls={x.char_class} size={128} />
        <div className="min-w-0 flex-1 basis-40 space-y-1">
          <div className="flex flex-wrap items-baseline gap-2">
            <h1 className="text-4xl leading-tight">{x.name}</h1>
            <CharStatusBadge status={x.status} />
            {x.is_placeholder && <span className="badge badge-plain">Placeholder</span>}
          </div>
          <p className="text-ink-700">{[x.ancestry, x.char_class, x.background].filter(Boolean).join(" · ")}</p>
          <p className="text-sm">
            <span className="font-semibold">Level {x.level}</span>
            {campaign.progression === "milestone" ? (
              <span className="text-ink-500"> · milestone levelling</span>
            ) : (
              <>
                {" "}
                · {x.xp.toLocaleString()} XP
                <XpBar campaign={campaign} xp={x.xp} level={x.level} />
              </>
            )}
          </p>
          <p className="text-sm text-ink-500">Played by {x.owner_name ?? "nobody yet"}</p>
          {x.sheet_url && (
            <a href={x.sheet_url} target="_blank" rel="noopener noreferrer" className="text-sm text-moss-700 underline">
              Character sheet ↗
            </a>
          )}
        </div>
      </section>

      {x.review_note && (
        <p className="rounded bg-parchment-200 px-3 py-2 text-sm">
          <span className="font-semibold">DM note:</span> {x.review_note}
        </p>
      )}

      {x.sheet_report && (x.status === "pending" || x.status === "rejected") && <SheetReportPanel report={x.sheet_report} />}

      {x.can_review && <ReviewPanel campaign={campaign} ch={x} />}

      {x.sheet_review && <SheetReviewPanel ch={x} isDm={isDm} />}

      {x.sheet && (
        <SheetBlock
          sheet={x.sheet}
          syncedAt={x.sheet_synced_at}
          marchesLevel={x.can_edit ? x.level : undefined}
          charId={x.id}
          gearCheck={(isDm || x.owner_id === me.id) && x.status !== "pending" && x.status !== "rejected"}
        />
      )}

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="min-w-0 space-y-5">
          {x.biography && (
            <section className="card space-y-2 p-5">
              <h2 className="text-xl">Story</h2>
              <p className="max-w-prose font-serif whitespace-pre-wrap">{x.biography}</p>
            </section>
          )}
          {x.status !== "pending" && x.status !== "rejected" && (
            <InventoryPanel campaign={campaign} ch={x} isDm={isDm} isOwner={x.owner_id === me.id} />
          )}
          {x.balances && <LedgerPanel campaign={campaign} ch={x} isDm={isDm} isOwner={x.owner_id === me.id} />}
          {(isDm || x.owner_id === me.id) && x.status !== "pending" && <HandoutsPanel c={campaign} characterId={x.id} isDm={false} />}
          {x.status !== "retired" && x.status !== "deceased" && <RollsPanel ch={x} />}
        </div>

        <div className="min-w-0 space-y-5">
          {defs.data && defs.data.length > 0 && (
            <section className="card">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                {defs.data.map((d) => (
                  <div key={d.id}>
                    <dt className="text-xs text-ink-500">{d.label}</dt>
                    <dd>{formatAttr(x.attributes[d.key])}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {(isDm || x.owner_id === me.id) && x.status === "active" && (
            <section className="card">
              <LocationPicker c={campaign} ch={x} />
            </section>
          )}
          {!(isDm || x.owner_id === me.id) && x.location_hub_name && <p className="text-sm text-ink-700">Staying in {x.location_hub_name}.</p>}
          {(isDm || x.owner_id === me.id) && x.status !== "pending" && <CharacterReputationPanel chId={x.id} />}
          {x.can_edit && !["retired", "deceased"].includes(x.status) && (
            <section className="card space-y-2">
              <SheetRefresh ch={x} />
              {x.sheet_provider && <SheetHistory ch={x} />}
            </section>
          )}
          {x.can_edit && <SectionPrivacy ch={x} />}
          <p className="px-1 text-sm text-ink-500">
            Started with {x.starting_xp.toLocaleString()} XP and {x.starting_gold.toLocaleString()} gp
            {x.approved_at && `, approved ${new Date(x.approved_at).toLocaleDateString()}`}.
          </p>
        </div>
      </div>

      {x.can_edit && <Actions campaign={campaign} ch={x} isDm={isDm} isOwner={x.owner_id === me.id} onEdit={() => setEditing(true)} />}
    </div>
  );
}

function XpBar({ campaign, xp, level }: { campaign: Campaign; xp: number; level: number }) {
  const rs = useRulesets().data?.find((r) => r.key === campaign.ruleset_key);
  if (!rs || level >= rs.xp_ladder.length) return null;
  const lo = rs.xp_ladder[level - 1];
  const hi = rs.xp_ladder[level];
  const pct = Math.max(0, Math.min(100, ((xp - lo) / (hi - lo)) * 100));
  return (
    <span className="mt-1 block">
      <span className="block h-2 w-full max-w-sm overflow-hidden rounded-full bg-parchment-300">
        <span className="block h-full bg-moss-600" style={{ width: `${pct}%` }} />
      </span>
      <span className="text-xs text-ink-500">
        {(hi - xp).toLocaleString()} XP to level {level + 1}
      </span>
    </span>
  );
}

function formatAttr(v: AttrValue | undefined) {
  if (v === undefined) return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  return String(v);
}

function ReviewPanel({ campaign, ch }: { campaign: Campaign; ch: Character }) {
  const [xp, setXp] = useState(ch.starting_xp);
  const [gold, setGold] = useState(ch.starting_gold);
  const ladder = useRulesets().data?.find((r) => r.key === campaign.ruleset_key)?.xp_ladder;
  const rep = ch.sheet_report;
  // XP that puts the character at the sheet's level (milestone sheets often show 0 XP).
  const sheetXp = rep && ladder ? Math.max(ladder[Math.min(Math.max(rep.level, 1), ladder.length) - 1], rep.xp) : null;
  const [note, setNote] = useState("");
  const review = useAction(
    (decision: "approve" | "reject") =>
      api.post(`/characters/${ch.id}/review`, { decision, note, starting_xp: xp, starting_gold: gold }),
    [["characters"]],
  );
  return (
    <section className="card space-y-2 border-warn-text/60">
      <h2 className="text-xl">Approve this character?</h2>
      <div className="flex flex-wrap gap-3 text-sm">
        <label>
          Starting XP <input className="input w-28" type="number" min={0} value={xp} onChange={(e) => setXp(+e.target.value)} />
        </label>
        <label>
          Starting gold <input className="input w-28" type="number" min={0} value={gold} onChange={(e) => setGold(+e.target.value)} />
        </label>
      </div>
      {rep && sheetXp !== null && (
        <button
          className="text-sm text-moss-700 underline"
          onClick={() => {
            setXp(sheetXp);
            setGold(rep.gold);
          }}
        >
          Use the sheet's values: level {rep.level} ({sheetXp.toLocaleString()} XP) and {rep.gold.toLocaleString()} gp
        </button>
      )}
      <p className="text-xs text-ink-500">These lock on approval. Later changes go through rewards.</p>
      <input className="input" placeholder="Note to the player (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex gap-2">
        <button className="btn btn-primary" onClick={() => review.mutate("approve")}>
          Approve
        </button>
        <button className="btn btn-danger" onClick={() => review.mutate("reject")}>
          Return for changes
        </button>
      </div>
      <ErrorText error={review.error} />
    </section>
  );
}

function Actions(props: { campaign: Campaign; ch: Character; isDm: boolean; isOwner: boolean; onEdit: () => void }) {
  const { campaign, ch, isDm, isOwner, onEdit } = props;
  const nav = useNavigate();
  const status = useAction((s: string) => api.post(`/characters/${ch.id}/status`, { status: s }), [["characters"]]);
  const del = useAction(() => api.del(`/characters/${ch.id}`), [["characters"]]);
  const approved = !["pending", "rejected"].includes(ch.status);
  const canDelete = !approved || (isDm && ch.is_placeholder);
  return (
    <section className="flex flex-wrap items-center gap-2">
      <button className="btn" onClick={onEdit}>
        Edit
      </button>
      {approved && isDm && (
        <select className="input w-40" value={ch.status} onChange={(e) => status.mutate(e.target.value)}>
          {["active", "retired", "deceased", "missing"].map((s) => (
            <option key={s} value={s}>
              {s[0].toUpperCase() + s.slice(1)}
            </option>
          ))}
        </select>
      )}
      {approved && !isDm && isOwner && ch.status === "active" && (
        <button className="btn" onClick={() => window.confirm(`Retire ${ch.name}? Only a DM can bring them back.`) && status.mutate("retired")}>
          Retire
        </button>
      )}
      {canDelete && (
        <button
          className="btn btn-danger ml-auto"
          onClick={() =>
            window.confirm(`Delete ${ch.name}?`) && del.mutate(undefined, { onSuccess: () => nav(`/c/${campaign.id}/characters`) })
          }
        >
          Delete
        </button>
      )}
      <ErrorText error={status.error ?? del.error} />
    </section>
  );
}

function CharacterForm({ campaign, existing, onDone }: { campaign: Campaign; existing?: Character; onDone?: () => void }) {
  const nav = useNavigate();
  const defs = useAttributeDefs(campaign.id).data ?? [];
  const members = useMembers(campaign.id).data ?? [];
  const me = useMe().data!;
  const isDm = campaign.my_role !== "player";
  const [f, setF] = useState({
    name: existing?.name ?? "",
    ancestry: existing?.ancestry ?? "",
    char_class: existing?.char_class ?? "",
    background: existing?.background ?? "",
    sheet_url: existing?.sheet_url ?? "",
    biography: existing?.biography ?? "",
  });
  const [attrs, setAttrs] = useState<Record<string, AttrValue>>(existing?.attributes ?? {});
  const [portrait, setPortrait] = useState<string | null>(existing?.portrait_id ?? null);
  const [placeholder, setPlaceholder] = useState(false);
  const [owner, setOwner] = useState(existing?.owner_id ?? me.id);
  const [importId, setImportId] = useState<string | null>(null);
  const onImported = (i: SheetImport) => {
    setF((cur) => ({
      ...cur,
      name: i.prefill.name || cur.name,
      ancestry: i.prefill.ancestry || cur.ancestry,
      char_class: i.prefill.char_class || cur.char_class,
      background: i.prefill.background || cur.background,
      sheet_url: i.prefill.sheet_url || cur.sheet_url,
      biography: cur.biography || i.prefill.biography,
    }));
    if (i.portrait_id) setPortrait((cur) => cur ?? i.portrait_id);
    setImportId(i.id);
  };
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  const upload = useAction((file: File) => api.upload<{ id: string }>(`/campaigns/${campaign.id}/media/portraits`, file), []);
  const save = useAction(async () => {
    const editableAttrs = Object.fromEntries(
      Object.entries(attrs).filter(([k]) => isDm || defs.find((d) => d.key === k)?.player_editable),
    );
    const body: Record<string, unknown> = { ...f, portrait_id: portrait, attributes: editableAttrs };
    if (isDm && owner !== (existing?.owner_id ?? me.id)) body.owner_id = owner;
    if (existing) return api.patch<Character>(`/characters/${existing.id}`, body);
    return api.post<Character>(`/campaigns/${campaign.id}/characters`, {
      ...body,
      is_placeholder: placeholder,
      import_id: importId ?? undefined,
      owner_id: isDm && owner !== me.id ? owner : undefined,
    });
  }, [["characters"]]);

  const submit = () =>
    save.mutate(undefined, {
      onSuccess: (ch) => (onDone ? onDone() : nav(`/c/${campaign.id}/characters/${(ch as Character).id}`)),
    });

  return (
    <div className="page-narrow">
      <h1 className="text-3xl">{existing ? `Edit ${existing.name}` : "New character"}</h1>
      {!existing && !isDm && !campaign.char_auto_approve && (
        <p className="text-sm text-ink-500">A DM will review your character before it can join adventures.</p>
      )}
      {!existing && <SheetImportBox campaign={campaign} onImported={onImported} />}
      <div className="card space-y-3">
        <div className="flex items-center gap-3">
          <Portrait id={portrait} name={f.name || "?"} cls={f.char_class} size={72} />
          <label className="btn cursor-pointer">
            {upload.isPending ? "Uploading…" : "Upload portrait"}
            <input
              type="file"
              accept="image/png,image/jpeg,image/webp"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) upload.mutate(file, { onSuccess: (m) => setPortrait((m as { id: string }).id) });
              }}
            />
          </label>
          <ErrorText error={upload.error} />
        </div>
        <Field label="Name">
          <input className="input" value={f.name} onChange={set("name")} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Ancestry">
            <input className="input" value={f.ancestry} onChange={set("ancestry")} placeholder="Half-elf" />
          </Field>
          <Field label="Class and level">
            <input className="input" value={f.char_class} onChange={set("char_class")} placeholder="Ranger 3" />
          </Field>
          <Field label="Background">
            <input className="input" value={f.background} onChange={set("background")} placeholder="Outlander" />
          </Field>
        </div>
        <Field label="Character sheet link (D&D Beyond or other)">
          <input className="input" value={f.sheet_url} onChange={set("sheet_url")} placeholder="https://www.dndbeyond.com/characters/…" />
        </Field>
        {defs.map((d) => (
          <AttrField key={d.id} d={d} value={attrs[d.key]} disabled={!isDm && !d.player_editable} onChange={(v) => setAttrs({ ...attrs, [d.key]: v })} />
        ))}
        <Field label="Biography">
          <textarea className="input min-h-32 font-serif" value={f.biography} onChange={set("biography")} />
        </Field>
        {isDm && (
          <div className="flex flex-wrap items-center gap-3 rounded bg-parchment-200 p-2 text-sm">
            <span className="text-xs font-semibold text-ink-500 uppercase">DM</span>
            <label>
              Player{" "}
              <select className="input inline w-44" value={owner} onChange={(e) => setOwner(e.target.value)}>
                {members.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name}
                  </option>
                ))}
              </select>
            </label>
            {!existing && (
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={placeholder} onChange={(e) => setPlaceholder(e.target.checked)} /> Placeholder (skips approval and the limit)
              </label>
            )}
          </div>
        )}
        <div className="flex gap-2">
          <button className="btn btn-primary" disabled={!f.name.trim() || save.isPending} onClick={submit}>
            {existing ? "Save" : isDm || campaign.char_auto_approve ? "Create" : "Submit for approval"}
          </button>
          <button className="btn" onClick={() => (onDone ? onDone() : nav(-1))}>
            Cancel
          </button>
        </div>
        <ErrorText error={save.error} />
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-semibold text-ink-500 uppercase">{label}</span>
      {children}
    </label>
  );
}

function AttrField({ d, value, disabled, onChange }: { d: AttributeDef; value: AttrValue | undefined; disabled: boolean; onChange: (v: AttrValue) => void }) {
  const label = `${d.label}${d.required ? " *" : ""}${disabled ? " (set by DM)" : ""}`;
  if (d.kind === "boolean")
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" disabled={disabled} checked={value === true} onChange={(e) => onChange(e.target.checked)} /> {label}
      </label>
    );
  return (
    <Field label={label}>
      {d.kind === "select" ? (
        <select className="input" disabled={disabled} value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          {d.options.map((o) => (
            <option key={o}>{o}</option>
          ))}
        </select>
      ) : (
        <input
          className="input"
          disabled={disabled}
          type={d.kind === "number" ? "number" : "text"}
          value={(value as string | number) ?? ""}
          onChange={(e) => onChange(d.kind === "number" ? (e.target.value === "" ? "" : +e.target.value) : e.target.value)}
        />
      )}
    </Field>
  );
}
