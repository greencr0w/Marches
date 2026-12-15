import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction, useCharacters, useHubs } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign } from "../lib/types";
import { Empty, ErrorText } from "./ui";

export interface Proposal {
  id: string;
  campaign_id: string;
  title: string;
  pitch: string;
  destination: string;
  hub_id: string | null;
  hub_name: string | null;
  level_min: number;
  level_max: number;
  when: string;
  status: "open" | "claimed" | "declined" | "withdrawn";
  author_id: string | null;
  author_name: string | null;
  created_at: string;
  interested: { user_id: string; name: string; character_id: string | null; character_name: string | null }[];
  decided_by_name: string | null;
  decided_at: string | null;
  decline_reason: string;
  adventure_id: string | null;
  i_am_in: boolean;
  can_edit: boolean;
  can_decide: boolean;
}

// Under "adventures" so the live adventures.updated event refreshes it.
const key = (cid: string) => ["adventures", "proposals", cid];

const STATUS: Record<Proposal["status"], [string, string]> = {
  open: ["Looking for a DM", "bg-warn-bg text-warn-text"],
  claimed: ["Claimed", "bg-moss-600 text-parchment-50"],
  declined: ["Declined", "bg-blood-600/15 text-blood-600"],
  withdrawn: ["Withdrawn", "bg-parchment-200 text-ink-500"],
};

function CharacterPick({ cid, value, onChange }: { cid: string; value: string; onChange: (v: string) => void }) {
  const mine = (useCharacters(cid, { mine: true }).data ?? []).filter((x) => x.status === "active");
  if (mine.length === 0) return null;
  return (
    <select className="input w-auto" aria-label="Character" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">No character yet</option>
      {mine.map((x) => (
        <option key={x.id} value={x.id}>
          {x.name} (level {x.level})
        </option>
      ))}
    </select>
  );
}

function NewProposal({ c, onDone }: { c: Campaign; onDone: () => void }) {
  const hubs = (useHubs(c.id).data ?? []).filter((h) => c.my_role !== "player" || h.discovered);
  const [d, setD] = useState({ title: "", pitch: "", destination: "", hub_id: "", level_min: 1, level_max: 20, when: "", character_id: "" });
  const save = useAction(
    () => api.post(`/campaigns/${c.id}/proposals`, { ...d, hub_id: d.hub_id || null, character_id: d.character_id || null }),
    [key(c.id)],
  );
  return (
    <form
      className="card space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(undefined, { onSuccess: onDone });
      }}
    >
      <h2 className="text-lg font-semibold">Propose an adventure</h2>
      <p className="text-sm text-ink-500">
        Where do you want to go, and why? Other players can say they're in. A DM who takes it on turns it into an adventure
        and schedules it.
      </p>
      <input className="input" required maxLength={160} placeholder="What's the plan? e.g. Clear the goblin den" value={d.title} onChange={(e) => setD({ ...d, title: e.target.value })} />
      <textarea className="input min-h-24" maxLength={5000} placeholder="The pitch: the rumour you heard, what you hope to find" value={d.pitch} onChange={(e) => setD({ ...d, pitch: e.target.value })} />
      <div className="grid gap-2 text-sm sm:grid-cols-2">
        <label>
          Destination
          <input className="input" maxLength={160} value={d.destination} onChange={(e) => setD({ ...d, destination: e.target.value })} />
        </label>
        {hubs.length > 0 && (
          <label>
            Setting out from
            <select className="input" value={d.hub_id} onChange={(e) => setD({ ...d, hub_id: e.target.value })}>
              <option value="">Anywhere</option>
              {hubs.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          When suits the players
          <input className="input" maxLength={200} placeholder="e.g. weekday evenings" value={d.when} onChange={(e) => setD({ ...d, when: e.target.value })} />
        </label>
        <div className="flex items-end gap-2">
          <label>
            Levels
            <input className="input w-20" type="number" min={1} max={20} value={d.level_min} onChange={(e) => setD({ ...d, level_min: +e.target.value })} />
          </label>
          <span className="pb-2">to</span>
          <input className="input w-20" aria-label="Highest level" type="number" min={1} max={20} value={d.level_max} onChange={(e) => setD({ ...d, level_max: +e.target.value })} />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>I'd go with</span>
        <CharacterPick cid={c.id} value={d.character_id} onChange={(v) => setD({ ...d, character_id: v })} />
      </div>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!d.title.trim() || save.isPending}>
          Propose it
        </button>
        <button type="button" className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </form>
  );
}

function ProposalCard({ p, c }: { p: Proposal; c: Campaign }) {
  const inv = [key(c.id)];
  const [charId, setCharId] = useState("");
  const join = useAction(() => api.post(`/proposals/${p.id}/interest`, { character_id: charId || null }), inv);
  const leave = useAction(() => api.del(`/proposals/${p.id}/interest`), inv);
  const withdraw = useAction(() => api.post(`/proposals/${p.id}/withdraw`), inv);
  const claim = useAction(() => api.post<Proposal>(`/proposals/${p.id}/claim`), inv);
  const decline = useAction((reason: string) => api.post(`/proposals/${p.id}/decline`, { reason }), inv);
  const [label, style] = STATUS[p.status];
  const open = p.status === "open";

  return (
    <article id={`proposal-${p.id}`} className={`card space-y-2 ${open ? "" : "opacity-80"}`}>
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-lg font-semibold">{p.title}</h3>
        <span className={`badge ${style}`}>{label}</span>
        <span className="ml-auto text-xs text-ink-500">
          Proposed by {p.author_name ?? "someone"} · {fmtDateTime(p.created_at)}
        </span>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-700">
        <span>
          Levels {p.level_min}–{p.level_max}
        </span>
        {p.hub_name && <span>From {p.hub_name}</span>}
        {p.destination && <span>→ {p.destination}</span>}
        {p.when && <span>When: {p.when}</span>}
      </div>
      {p.pitch && <p className="font-serif whitespace-pre-wrap">{p.pitch}</p>}
      <p className="text-sm">
        <span className="font-semibold">{p.interested.length} in:</span>{" "}
        {p.interested.length === 0
          ? <span className="text-ink-500 italic">nobody yet</span>
          : p.interested.map((i) => `${i.name}${i.character_name ? ` (${i.character_name})` : ""}`).join(", ")}
      </p>
      {p.status === "claimed" && (
        <p className="text-sm text-moss-700">
          {p.decided_by_name} will run it.{" "}
          {p.adventure_id ? (
            <Link className="underline" to={`/c/${c.id}/adventures/${p.adventure_id}`}>
              {c.my_role === "player" ? "Sign up" : "Open the adventure"}
            </Link>
          ) : (
            "You'll be told when it opens for signups."
          )}
        </p>
      )}
      {p.status === "declined" && (
        <p className="text-sm text-blood-600">
          Declined by {p.decided_by_name}
          {p.decline_reason ? `: ${p.decline_reason}` : "."}
        </p>
      )}
      {open && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {p.i_am_in ? (
            <button className="btn" onClick={() => leave.mutate(undefined)}>
              I'm out
            </button>
          ) : (
            <>
              <CharacterPick cid={c.id} value={charId} onChange={setCharId} />
              <button className="btn btn-primary" onClick={() => join.mutate(undefined)}>
                I'm in
              </button>
            </>
          )}
          {p.can_edit && (
            <button className="btn" onClick={() => confirm("Withdraw this proposal?") && withdraw.mutate(undefined)}>
              Withdraw
            </button>
          )}
          {p.can_decide && (
            <span className="ml-auto flex gap-2">
              <button
                className="btn btn-primary"
                title="Make it a draft adventure that you run"
                onClick={() => claim.mutate(undefined)}
              >
                Claim and run it
              </button>
              <button
                className="btn btn-danger"
                onClick={() => {
                  const reason = prompt("Decline this proposal. Reason (the players will see it):");
                  if (reason !== null) decline.mutate(reason);
                }}
              >
                Decline
              </button>
            </span>
          )}
        </div>
      )}
      <ErrorText error={join.error ?? leave.error ?? withdraw.error ?? claim.error ?? decline.error} />
    </article>
  );
}

/** Player-proposed adventures: pitch, say you're in, and a DM claims one to run it. */
export function ProposalsView({ c }: { c: Campaign }) {
  const [showClosed, setShowClosed] = useState(false);
  const [creating, setCreating] = useState(false);
  const q = useQuery({ queryKey: key(c.id), queryFn: () => api.get<Proposal[]>(`/campaigns/${c.id}/proposals`) });
  const all = q.data ?? [];
  const shown = all.filter((p) => showClosed || p.status === "open");
  const canPropose = c.player_proposals || c.my_role !== "player";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-ink-500">
          Players pitch adventures here. Say you're in to show a DM there's a party ready; a DM claims one to run it.
        </p>
        <label className="ml-auto flex items-center gap-1 text-sm">
          <input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} /> Show claimed and closed
        </label>
        {canPropose && !creating && (
          <button className="btn btn-primary" onClick={() => setCreating(true)}>
            Propose an adventure
          </button>
        )}
      </div>
      {creating && <NewProposal c={c} onDone={() => setCreating(false)} />}
      {q.isSuccess && shown.length === 0 && !creating && (
        <Empty>{canPropose ? "No open proposals. Where would your character like to go?" : "This campaign doesn't take proposals."}</Empty>
      )}
      {shown.map((p) => (
        <ProposalCard key={p.id} p={p} c={c} />
      ))}
    </div>
  );
}
