import { useMemo, useState } from "react";
import { AdventureFieldChips, AdventureFieldInputs } from "../components/AdventureFields";
import { RewardsPanel } from "../components/Ledger";
import { SessionWorldPanel } from "../components/SessionWorld";
import { PollForm, SeriesForm } from "../components/Scheduling";
import { HandoutsPanel } from "../components/Handouts";
import { ListInput, PartySafetyPanel, useTableSafety } from "./SafetyPage";
import { useWorldCalendar } from "./WorldCalendarPage";
import { AdventureReputationPanel, useFactions } from "./FactionsPage";
import { Link, useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { AdventureStateBadge, Empty, ErrorText, Portrait, SignupBadge } from "../components/ui";
import { Seats } from "../components/AdventureCard";
import { WorldScene } from "../art/HexScene";
import { api } from "../lib/api";
import { useAction, useAdventure, useAdventureFields, useCharacters, useHubs, useLeads, useMapView, useMaps, useMe, useMembers } from "../lib/queries";
import { relative, sessionTime } from "../lib/time";
import type { Adventure, AttrValue, Campaign, PrereqKind, Signup } from "../lib/types";

export default function AdventurePage() {
  const c = useOutletContext<Campaign>();
  const { advId } = useParams();
  const [params] = useSearchParams();
  if (!advId) return <AdventureForm campaign={c} log={params.get("log") === "1"} />;
  return <AdventureView campaign={c} id={advId} />;
}

function AdventureView({ campaign, id }: { campaign: Campaign; id: string }) {
  const q = useAdventure(id);
  const fields = useAdventureFields(campaign.id).data ?? [];
  const [editing, setEditing] = useState(false);
  const hubHex = useHubs(campaign.id).data?.find((h) => h.id === q.data?.hub_id)?.hex_id;
  if (q.isError) return <div className="p-8">Adventure not found.</div>;
  if (!q.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const a = q.data;
  if (editing) return <AdventureForm campaign={campaign} existing={a} onDone={() => setEditing(false)} />;

  return (
    <div className="page">
      <Link to={`/c/${campaign.id}/adventures`} className="text-sm text-ink-500 hover:underline">
        ← All adventures
      </Link>
      <section className="card overflow-hidden p-0">
        <WorldScene cid={campaign.id} hexId={a.start_hex_id ?? hubHex} className="block h-32 w-full border-b border-ink-700/15 sm:h-40" />
        <div className="space-y-2.5 p-5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-4xl leading-tight">{a.title}</h1>
            <AdventureStateBadge state={a.state} />
            {a.signup_mode === "approval" && <span className="badge badge-plain">DM approves signups</span>}
          </div>
          <p className="text-ink-700">
            {sessionTime(a.starts_at, a.timezone)}
            {a.starts_at && a.state !== "completed" && ` · ${relative(a.starts_at)}`} · {Math.round(a.duration_minutes / 6) / 10} h
          </p>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-700">
            <Seats taken={a.confirmed} max={a.max_players} />
            <span>needs {a.min_players} to run</span>
            <span>
              Levels {a.level_min}–{a.level_max}
            </span>
            <span>DM {a.dm_name ?? "not set"}</span>
            {a.hub_id && a.hub_name && (
              <Link className="underline" to={`/c/${campaign.id}/hubs/${a.hub_id}`}>
                From {a.hub_name}
              </Link>
            )}
            {a.start_hex_label && <span>Starts at {a.start_hex_label}</span>}
            {a.destination && <span>Heading for {a.destination}</span>}
            <AdventureFieldChips defs={fields} values={a.attributes ?? {}} />
            {a.tags.map((t) => (
              <span key={t} className="badge badge-plain">
                {t}
              </span>
            ))}
          </div>
          {(a.rep_requirements ?? []).length > 0 && (
            <p className="text-sm text-ink-700">
              <span className="font-semibold">Needs:</span> {a.rep_requirements!.map((r) => r.label).join(", ")}
            </p>
          )}
          {a.world_date && <p className="text-sm text-ink-700">In the world: {a.world_date}</p>}
          {a.content_notes.length > 0 && (
            <p className="text-sm text-ink-700">
              <span className="font-semibold">Content notes:</span> {a.content_notes.join(", ")}
            </p>
          )}
          {a.my_line_matches.length > 0 && (
            <p className="rounded bg-warn-bg p-2 text-sm text-warn-text">
              Heads up: this adventure includes {a.my_line_matches.join(", ")}, which you listed as a line.
            </p>
          )}
          {a.state === "scheduled" && a.publish_at && <p className="text-sm text-ink-500">Opens for signups {sessionTime(a.publish_at, a.timezone)}.</p>}
          {a.cancelled_reason && <p className="text-sm text-blood-600">Cancelled: {a.cancelled_reason}</p>}
          {campaign.my_role !== "player" && <GateSummary a={a} />}
          {a.summary && <div className="pt-2 font-serif whitespace-pre-wrap">{a.summary}</div>}
          {a.vtt_url && (
            <a href={a.vtt_url} target="_blank" rel="noopener noreferrer" className="inline-block text-sm text-moss-700 underline">
              Join the game table ↗
            </a>
          )}
        </div>
      </section>

      <MySignup a={a} campaign={campaign} />
      <SignupList a={a} />
      <SessionWorldPanel a={a} campaign={campaign} />
      <HandoutsPanel c={campaign} adventureId={a.id} isDm={a.can_manage} />
      {a.can_manage && a.status === "completed" && <RewardsPanel a={a} campaign={campaign} />}
      {a.can_manage && a.status === "completed" && <AdventureReputationPanel c={campaign} a={a} />}
      {a.can_manage && <PartySafetyPanel advId={a.id} />}
      {a.can_manage && <DmActions a={a} campaign={campaign} onEdit={() => setEditing(true)} />}
    </div>
  );
}

const PREREQ_LABEL: Record<PrereqKind, string> = {
  hub: "Hub discovered",
  hex: "Hex revealed",
  rumour: "Rumour known",
  quest: "Quest known",
  quest_done: "Quest completed",
};

/** DMs: why players can or can't see this adventure yet. */
function GateSummary({ a }: { a: Adventure }) {
  if (a.prerequisites.length === 0 && !a.gate_override) return null;
  return (
    <div className="dm-only text-sm">
      <p className="font-semibold">
        {a.visible_to_players
          ? a.gate_override && a.prerequisites.some((p) => !p.met)
            ? "Shown to players by DM override"
            : "Unlocked: players can see this"
          : "Hidden from players until:"}
      </p>
      <ul className="mt-1 space-y-0.5">
        {a.prerequisites.map((p) => (
          <li key={p.kind + p.id}>
            {p.met ? "✓" : "○"} {PREREQ_LABEL[p.kind]}: {p.label}
          </li>
        ))}
      </ul>
    </div>
  );
}

function MySignup({ a, campaign }: { a: Adventure; campaign: Campaign }) {
  const me = useMe().data!;
  const chars = useCharacters(campaign.id, { mine: true, status: "active" });
  const eligible = (chars.data ?? []).filter((ch) => ch.level >= a.level_min && ch.level <= a.level_max);
  const [charId, setCharId] = useState("");
  const [note, setNote] = useState("");
  const inv = [["adventures"]];
  const join = useAction(() => api.post(`/adventures/${a.id}/signups`, { character_id: charId || eligible[0]?.id, note }), inv);
  const leave = useAction((sid: string) => api.del(`/signups/${sid}`), inv);

  if (a.dm_id === me.id) return null;
  if (a.my_signup) {
    const s = a.my_signup;
    return (
      <section className="card flex flex-wrap items-center gap-3">
        <span>
          You're signed up with <span className="font-semibold">{s.character_name}</span>
        </span>
        <SignupBadge status={s.status} position={s.waitlist_position} />
        {s.status === "waitlisted" && <span className="text-sm text-ink-500">You'll move up automatically if a seat opens.</span>}
        {s.can_withdraw && (
          <button className="btn ml-auto" onClick={() => window.confirm("Withdraw from this adventure?") && leave.mutate(s.id)}>
            Withdraw
          </button>
        )}
        <ErrorText error={leave.error} />
      </section>
    );
  }
  if (a.state !== "open" && a.state !== "full") return null;
  return (
    <section className="card space-y-2">
      <h2 className="text-xl">{a.state === "full" ? "Join the waitlist" : "Sign up"}</h2>
      {chars.isSuccess && eligible.length === 0 ? (
        <p className="text-sm text-ink-500">
          You have no active characters of level {a.level_min}–{a.level_max}.{" "}
          <Link className="underline" to={`/c/${campaign.id}/characters/new`}>
            Make one
          </Link>
          .
        </p>
      ) : (
        <div className="flex flex-wrap gap-2">
          <select className="input w-56" value={charId || eligible[0]?.id || ""} onChange={(e) => setCharId(e.target.value)}>
            {eligible.map((ch) => (
              <option key={ch.id} value={ch.id}>
                {ch.name} (level {ch.level})
              </option>
            ))}
          </select>
          <input className="input flex-1" placeholder="Note for the DM (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn btn-primary" disabled={join.isPending} onClick={() => join.mutate(undefined)}>
            {a.state === "full" ? "Join waitlist" : a.signup_mode === "approval" ? "Ask to join" : "Sign up"}
          </button>
        </div>
      )}
      <ErrorText error={join.error} />
    </section>
  );
}

function SignupList({ a }: { a: Adventure }) {
  const [sortFair, setSortFair] = useState(false);
  const inv = [["adventures"]];
  const decide = useAction(({ id, d }: { id: string; d: "approve" | "reject" }) => api.post(`/signups/${id}/decide`, { decision: d }), inv);
  const remove = useAction((id: string) => api.del(`/signups/${id}`), inv);
  const signups = useMemo(() => {
    const list = [...(a.signups ?? [])];
    const rank: Record<string, number> = { confirmed: 0, attended: 0, no_show: 1, pending: 2, waitlisted: 3 };
    list.sort((x, y) =>
      sortFair && x.fairness && y.fairness
        ? x.fairness.sessions_30d - y.fairness.sessions_30d
        : (rank[x.status] ?? 9) - (rank[y.status] ?? 9) || (x.waitlist_position ?? 0) - (y.waitlist_position ?? 0),
    );
    return list;
  }, [a.signups, sortFair]);
  const showFair = signups.some((s) => s.fairness);

  return (
    <section className="card space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="text-xl">Party</h2>
        <span className="text-sm text-ink-700">
          <Seats taken={a.confirmed} max={a.max_players} />
        </span>
        {showFair && (
          <label className="ml-auto flex items-center gap-1 text-sm">
            <input type="checkbox" checked={sortFair} onChange={(e) => setSortFair(e.target.checked)} /> Fewest recent sessions first
          </label>
        )}
      </div>
      {signups.length === 0 && <Empty>No one has signed up yet.</Empty>}
      <ul className="divide-y divide-ink-700/10">
        {signups.map((s) => (
          <SignupRow key={s.id} s={s} onDecide={(d) => decide.mutate({ id: s.id, d })} onRemove={() => remove.mutate(s.id)} manage={a.can_manage} />
        ))}
      </ul>
      <ErrorText error={decide.error ?? remove.error} />
    </section>
  );
}

function SignupRow({ s, onDecide, onRemove, manage }: { s: Signup; onDecide: (d: "approve" | "reject") => void; onRemove: () => void; manage: boolean }) {
  const f = s.fairness;
  return (
    <li className="flex flex-wrap items-center gap-3 py-2">
      <Portrait id={s.portrait_id} name={s.character_name} size={44} />
      <div className="min-w-0 flex-1">
        <div className="font-medium">
          {s.character_name} <span className="text-sm text-ink-500">Lv {s.character_level}</span>
        </div>
        <div className="text-xs text-ink-500">
          {s.user_name}
          {s.note && ` · “${s.note}”`}
        </div>
      </div>
      {f && (
        <div className="flex gap-1 text-xs">
          {f.new_player && <span className="badge badge-ok">New player</span>}
          <span className="badge badge-plain" title="Sessions in the last 30 days">
            {f.sessions_30d} in 30d
          </span>
          <span className="badge badge-plain">{f.last_played ? `last ${new Date(f.last_played).toLocaleDateString()}` : "never played"}</span>
        </div>
      )}
      <SignupBadge status={s.status} position={s.waitlist_position} />
      {s.can_decide && (
        <>
          <button className="btn btn-primary" onClick={() => onDecide("approve")}>
            Approve
          </button>
          <button className="btn" onClick={() => onDecide("reject")}>
            Decline
          </button>
        </>
      )}
      {manage && s.can_withdraw && !s.can_decide && (
        <button className="text-sm text-blood-600" onClick={() => window.confirm(`Remove ${s.character_name}?`) && onRemove()}>
          Remove
        </button>
      )}
    </li>
  );
}

function DmActions({ a, campaign, onEdit }: { a: Adventure; campaign: Campaign; onEdit: () => void }) {
  const nav = useNavigate();
  const inv = [["adventures"]];
  const publish = useAction(() => api.post(`/adventures/${a.id}/publish`, {}), inv);
  const cancel = useAction((reason: string) => api.post(`/adventures/${a.id}/cancel`, { reason }), inv);
  const clone = useAction(() => api.post<Adventure>(`/adventures/${a.id}/clone`), inv);
  const [completing, setCompleting] = useState(false);
  const [tool, setTool] = useState<"" | "poll" | "series">("");
  const live = a.status === "draft" || a.status === "open";

  return (
    <section className="card space-y-2">
      <h2 className="text-xl">DM tools</h2>
      <div className="flex flex-wrap gap-2">
        {live && (
          <button className="btn" onClick={onEdit}>
            Edit
          </button>
        )}
        {a.status === "draft" && (
          <button className="btn btn-primary" onClick={() => publish.mutate(undefined)}>
            Open signups now
          </button>
        )}
        {a.status === "open" && (
          <button className="btn btn-primary" onClick={() => setCompleting(!completing)}>
            Mark completed
          </button>
        )}
        <button className="btn" onClick={() => clone.mutate(undefined, { onSuccess: (x) => nav(`/c/${campaign.id}/adventures/${(x as Adventure).id}`) })}>
          Run it again (clone)
        </button>
        {a.status === "draft" && (
          <button className="btn" onClick={() => setTool(tool === "poll" ? "" : "poll")}>
            Ask players for a time
          </button>
        )}
        {live && a.starts_at && !a.series_id && (
          <button className="btn" onClick={() => setTool(tool === "series" ? "" : "series")}>
            Repeat it
          </button>
        )}
        {a.series_id && (
          <Link className="btn" to={`/c/${campaign.id}/adventures?tab=repeating`}>
            Repeats: manage dates
          </Link>
        )}
        {live && (
          <button
            className="btn btn-danger ml-auto"
            onClick={() => {
              const reason = window.prompt("Cancel this adventure? Everyone signed up will be told. Reason (optional):");
              if (reason !== null) cancel.mutate(reason);
            }}
          >
            Cancel adventure
          </button>
        )}
      </div>
      {completing && <CompleteForm a={a} onDone={() => setCompleting(false)} />}
      {tool === "poll" && <PollForm a={a} onDone={() => setTool("")} />}
      {tool === "series" && <SeriesForm a={a} onDone={() => setTool("")} />}
      <ErrorText error={publish.error ?? cancel.error ?? clone.error} />
    </section>
  );
}

function CompleteForm({ a, onDone }: { a: Adventure; onDone: () => void }) {
  const confirmed = (a.signups ?? []).filter((s) => s.status === "confirmed");
  const [absent, setAbsent] = useState<Set<string>>(new Set());
  const cal = useWorldCalendar(a.campaign_id).data;
  const [worldDays, setWorldDays] = useState(0);
  const complete = useAction(
    () =>
      api.post(`/adventures/${a.id}/complete`, {
        attendance: Object.fromEntries([...absent].map((id) => [id, "no_show"])),
        world_days: worldDays,
      }),
    [["adventures"], ["world-calendar", a.campaign_id]],
  );
  return (
    <div className="space-y-2 rounded border border-ink-700/20 p-3 text-sm">
      <p>Who actually played? Untick anyone who didn't show.</p>
      {confirmed.map((s) => (
        <label key={s.id} className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={!absent.has(s.id)}
            onChange={(e) => {
              const n = new Set(absent);
              if (e.target.checked) n.delete(s.id);
              else n.add(s.id);
              setAbsent(n);
            }}
          />
          {s.character_name} ({s.user_name})
        </label>
      ))}
      {cal?.configured && cal.pace === "manual" && (
        <label className="flex items-center gap-2">
          In-world days it took
          <input className="input w-20" type="number" min={0} max={3650} value={worldDays} onChange={(e) => setWorldDays(Math.max(0, +e.target.value))} />
          <span className="text-ink-500">(moves the world's date on from {cal.today_label})</span>
        </label>
      )}
      <button className="btn btn-primary" onClick={() => complete.mutate(undefined, { onSuccess: onDone })}>
        Complete adventure
      </button>
      <ErrorText error={complete.error} />
    </div>
  );
}

function AdventureForm({ campaign, existing, log = false, onDone }: { campaign: Campaign; existing?: Adventure; log?: boolean; onDone?: () => void }) {
  const nav = useNavigate();
  const me = useMe().data!;
  const members = useMembers(campaign.id).data ?? [];
  const mapId = useMaps(campaign.id).data?.[0]?.id;
  const mapView = useMapView(mapId, false).data;
  const hexes = (mapView?.cells ?? []).filter((x) => x.label).sort((x, y) => x.label.localeCompare(y.label));
  const allChars = useCharacters(campaign.id, { status: "active" }, log).data ?? [];
  const fieldDefs = useAdventureFields(campaign.id).data ?? [];
  const [attrs, setAttrs] = useState<Record<string, AttrValue | null>>(existing?.attributes ?? {});
  const [f, setF] = useState({
    title: existing?.title ?? "",
    summary: existing?.summary ?? "",
    starts_at_local: existing?.starts_at_local ?? "",
    duration_minutes: existing?.duration_minutes ?? 240,
    min_players: existing?.min_players ?? 3,
    max_players: existing?.max_players ?? 5,
    level_min: existing?.level_min ?? 1,
    level_max: existing?.level_max ?? 20,
    start_hex_id: existing?.start_hex_id ?? "",
    destination: existing?.destination ?? "",
    vtt_url: existing?.vtt_url ?? "",
    tags: existing?.tags.join(", ") ?? "",
    content_notes: existing?.content_notes ?? ([] as string[]),
    rep_requirements: (existing?.rep_requirements ?? []).map(({ faction_id, min }) => ({ faction_id, min })),
    signup_mode: existing?.signup_mode ?? (campaign.signup_requires_approval ? "approval" : "auto"),
    dm_id: existing?.dm_id ?? me.id,
    hub_id: existing?.hub_id ?? "",
    gate_override: existing?.gate_override ?? false,
  });
  // The hub itself is listed among an adventure's gates; only the extra ones are edited here.
  const tableSafety = useTableSafety(campaign.id).data;
  const factions = useFactions(campaign.id).data ?? [];
  const [prereqs, setPrereqs] = useState<{ kind: PrereqKind; id: string }[]>(
    (existing?.prerequisites ?? []).filter((p) => !(p.kind === "hub" && p.id === existing?.hub_id)).map(({ kind, id }) => ({ kind, id })),
  );
  const [publish, setPublish] = useState<"draft" | "now" | "schedule">("now");
  const [publishAt, setPublishAt] = useState("");
  const [party, setParty] = useState<Set<string>>(new Set());
  const set = (k: keyof typeof f, numeric = false) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: numeric ? +e.target.value : e.target.value });

  const save = useAction(async () => {
    const body = {
      ...f,
      starts_at_local: f.starts_at_local || null,
      start_hex_id: f.start_hex_id || null,
      hub_id: f.hub_id || null,
      prerequisites: prereqs,
      tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean),
      // On edit send nulls so cleared fields are removed; on create leave empty ones out.
      attributes: existing ? attrs : Object.fromEntries(Object.entries(attrs).filter(([, v]) => v !== null)),
      dm_id: campaign.my_role === "admin" ? f.dm_id : undefined,
    };
    if (existing) return api.patch<Adventure>(`/adventures/${existing.id}`, body);
    if (log) return api.post<Adventure>(`/campaigns/${campaign.id}/adventures/log`, { ...body, character_ids: [...party] });
    return api.post<Adventure>(`/campaigns/${campaign.id}/adventures`, { ...body, publish, publish_at_local: publishAt || null });
  }, [["adventures"]]);

  const field = "space-y-1 text-sm";
  const lbl = "text-xs font-semibold text-ink-500 uppercase";
  return (
    <div className="page-narrow">
      <h1 className="text-3xl">{existing ? `Edit ${existing.title}` : log ? "Log a past session" : "New adventure"}</h1>
      <div className="card space-y-3">
        <label className={`block ${field}`}>
          <span className={lbl}>Title</span>
          <input className="input" value={f.title} onChange={set("title")} placeholder="The Ruins Beneath Blackwater" />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className={field}>
            <span className={lbl}>Starts ({campaign.timezone})</span>
            <input className="input" type="datetime-local" value={f.starts_at_local} onChange={set("starts_at_local")} />
          </label>
          <label className={field}>
            <span className={lbl}>Length (minutes)</span>
            <input className="input" type="number" min={15} step={15} value={f.duration_minutes} onChange={set("duration_minutes", true)} />
          </label>
        </div>
        {!log && (
          <div className="grid gap-3 sm:grid-cols-4">
            <label className={field}>
              <span className={lbl}>Min players</span>
              <input className="input" type="number" min={1} value={f.min_players} onChange={set("min_players", true)} />
            </label>
            <label className={field}>
              <span className={lbl}>Seats</span>
              <input className="input" type="number" min={1} value={f.max_players} onChange={set("max_players", true)} />
            </label>
            <label className={field}>
              <span className={lbl}>Min level</span>
              <input className="input" type="number" min={1} max={20} value={f.level_min} onChange={set("level_min", true)} />
            </label>
            <label className={field}>
              <span className={lbl}>Max level</span>
              <input className="input" type="number" min={1} max={20} value={f.level_max} onChange={set("level_max", true)} />
            </label>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className={field}>
            <span className={lbl}>Starting point</span>
            <select className="input" value={f.start_hex_id} onChange={set("start_hex_id")}>
              <option value="">—</option>
              {hexes.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.label}
                </option>
              ))}
            </select>
          </label>
          <label className={field}>
            <span className={lbl}>Destination</span>
            <input className="input" value={f.destination} onChange={set("destination")} placeholder="The Old Barrow" />
          </label>
        </div>
        {!log && (
          <GateFields
            campaign={campaign}
            hubId={f.hub_id}
            setHubId={(v) => setF({ ...f, hub_id: v })}
            override={f.gate_override}
            setOverride={(v) => setF({ ...f, gate_override: v })}
            prereqs={prereqs}
            setPrereqs={setPrereqs}
            hexes={hexes}
          />
        )}
        <AdventureFieldInputs defs={fieldDefs} values={attrs} onChange={setAttrs} />
        <label className={`block ${field}`}>
          <span className={lbl}>Pitch</span>
          <textarea className="input min-h-28 font-serif" value={f.summary} onChange={set("summary")} />
        </label>
        {!log && (
          <div className="grid gap-3 sm:grid-cols-2">
            <label className={field}>
              <span className={lbl}>Game table link (shown to the party only)</span>
              <input className="input" value={f.vtt_url} onChange={set("vtt_url")} placeholder="https://…" />
            </label>
            <label className={field}>
              <span className={lbl}>Tags</span>
              <input className="input" value={f.tags} onChange={set("tags")} placeholder="dungeon, horror" />
            </label>
          </div>
        )}
        {!log && factions.length > 0 && (
          <div className={field}>
            <span className={lbl}>Standing needed to sign up</span>
            {f.rep_requirements.map((r, i) => {
              const fac = factions.find((x) => x.id === r.faction_id);
              const put = (v: Partial<typeof r>) => setF({ ...f, rep_requirements: f.rep_requirements.map((x, j) => (j === i ? { ...x, ...v } : x)) });
              return (
                <div key={i} className="flex flex-wrap gap-2">
                  <select className="input" value={r.min} onChange={(e) => put({ min: +e.target.value })}>
                    {(fac?.ranks ?? []).map((k) => (
                      <option key={k.min} value={k.min}>
                        {k.name}
                      </option>
                    ))}
                  </select>
                  <span className="self-center">with</span>
                  <select className="input" value={r.faction_id} onChange={(e) => put({ faction_id: e.target.value, min: factions.find((x) => x.id === e.target.value)?.ranks.find((k) => k.min > 0)?.min ?? 0 })}>
                    {factions.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name}
                      </option>
                    ))}
                  </select>
                  <button type="button" className="btn px-2" aria-label="Remove requirement" onClick={() => setF({ ...f, rep_requirements: f.rep_requirements.filter((_, j) => j !== i) })}>
                    ✕
                  </button>
                </div>
              );
            })}
            <button
              type="button"
              className="btn text-xs"
              onClick={() =>
                setF({ ...f, rep_requirements: [...f.rep_requirements, { faction_id: factions[0].id, min: factions[0].ranks.find((k) => k.min > 0)?.min ?? 0 }] })
              }
            >
              Add a requirement
            </button>
          </div>
        )}
        {!log && (
          <label className={`${field} block`}>
            <span className={lbl}>Content notes (players with matching lines are warned)</span>
            <ListInput value={f.content_notes} onChange={(content_notes) => setF({ ...f, content_notes })} suggestions={tableSafety?.content_notes ?? []} />
          </label>
        )}
        {!log && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.signup_mode === "approval"} onChange={(e) => setF({ ...f, signup_mode: e.target.checked ? "approval" : "auto" })} />
            I'll approve each signup myself
          </label>
        )}
        {campaign.my_role === "admin" && (
          <label className={`block ${field}`}>
            <span className={lbl}>DM</span>
            <select className="input" value={f.dm_id ?? ""} onChange={set("dm_id")}>
              {members
                .filter((m) => m.role !== "player")
                .map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name}
                  </option>
                ))}
            </select>
          </label>
        )}
        {log && (
          <div className="space-y-1 text-sm">
            <span className={lbl}>Who played</span>
            <div className="grid gap-1 sm:grid-cols-2">
              {allChars.map((ch) => (
                <label key={ch.id} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={party.has(ch.id)}
                    onChange={(e) => {
                      const n = new Set(party);
                      if (e.target.checked) n.add(ch.id);
                      else n.delete(ch.id);
                      setParty(n);
                    }}
                  />
                  {ch.name} <span className="text-ink-500">({ch.owner_name})</span>
                </label>
              ))}
            </div>
          </div>
        )}
        {!existing && !log && (
          <div className="flex flex-wrap items-center gap-3 rounded bg-parchment-200 p-2 text-sm">
            {(
              [
                ["now", "Open signups now"],
                ["schedule", "Open signups later"],
                ["draft", "Save as draft"],
              ] as const
            ).map(([k, label]) => (
              <label key={k} className="flex items-center gap-1">
                <input type="radio" checked={publish === k} onChange={() => setPublish(k)} /> {label}
              </label>
            ))}
            {publish === "schedule" && <input className="input w-56" type="datetime-local" value={publishAt} onChange={(e) => setPublishAt(e.target.value)} />}
          </div>
        )}
        <div className="flex gap-2">
          <button
            className="btn btn-primary"
            disabled={!f.title.trim() || save.isPending || (log && !f.starts_at_local)}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: (x) => (onDone ? onDone() : nav(`/c/${campaign.id}/adventures/${(x as Adventure).id}`)),
              })
            }
          >
            {existing ? "Save" : log ? "Log session" : "Create"}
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

type PrereqDraft = { kind: PrereqKind; id: string };

function GateFields(props: {
  campaign: Campaign;
  hubId: string;
  setHubId: (v: string) => void;
  override: boolean;
  setOverride: (v: boolean) => void;
  prereqs: PrereqDraft[];
  setPrereqs: (v: PrereqDraft[]) => void;
  hexes: { id: string; label: string }[];
}) {
  const { campaign, hubId, setHubId, override, setOverride, prereqs, setPrereqs, hexes } = props;
  const hubs = useHubs(campaign.id).data ?? [];
  const leads = useLeads(campaign.id).data ?? [];
  const [kind, setKind] = useState<PrereqKind>("rumour");
  const options: { id: string; label: string }[] =
    kind === "hub"
      ? hubs.map((h) => ({ id: h.id, label: h.name }))
      : kind === "hex"
        ? hexes
        : leads.filter((x) => x.kind === (kind === "rumour" ? "rumour" : "quest")).map((x) => ({ id: x.id, label: x.title }));
  const name = (p: PrereqDraft) =>
    (p.kind === "hub" ? hubs.find((h) => h.id === p.id)?.name : p.kind === "hex" ? hexes.find((h) => h.id === p.id)?.label : leads.find((x) => x.id === p.id)?.title) ?? "…";
  const lbl = "text-xs font-semibold text-ink-500 uppercase";
  return (
    <fieldset className="space-y-2 rounded border border-ink-700/20 p-3 text-sm">
      <legend className={`${lbl} px-1`}>Who can see it</legend>
      <label className="block space-y-1">
        <span className={lbl}>Starting hub</span>
        <select className="input" value={hubId} onChange={(e) => setHubId(e.target.value)}>
          <option value="">— (no hub: not gated by one)</option>
          {hubs.map((h) => (
            <option key={h.id} value={h.id}>
              {h.name}
              {h.discovered ? "" : " (undiscovered)"}
            </option>
          ))}
        </select>
      </label>
      <div className="space-y-1">
        <span className={lbl}>Also requires</span>
        {prereqs.map((p, i) => (
          <div key={p.kind + p.id} className="flex items-center gap-2">
            <span>
              {PREREQ_LABEL[p.kind]}: {name(p)}
            </span>
            <button type="button" className="text-blood-600 underline" onClick={() => setPrereqs(prereqs.filter((_, j) => j !== i))}>
              remove
            </button>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          <select className="input w-44" value={kind} onChange={(e) => setKind(e.target.value as PrereqKind)}>
            {Object.entries(PREREQ_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select
            className="input w-56"
            value=""
            onChange={(e) => e.target.value && setPrereqs([...prereqs.filter((p) => !(p.kind === kind && p.id === e.target.value)), { kind, id: e.target.value }])}
          >
            <option value="">Add…</option>
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />
        Show to players anyway (DM override)
      </label>
    </fieldset>
  );
}
