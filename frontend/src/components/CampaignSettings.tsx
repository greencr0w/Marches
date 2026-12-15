import { useState } from "react";
import { api } from "../lib/api";
import { useAction, useAttributeDefs } from "../lib/queries";
import type { AttributeDef, Campaign } from "../lib/types";
import { ErrorText } from "./ui";

const ZONES: string[] = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? ["UTC"];

export function CampaignSettings({ c }: { c: Campaign }) {
  const [s, setS] = useState({
    name: c.name,
    description: c.description,
    timezone: c.timezone,
    char_auto_approve: c.char_auto_approve,
    char_limit_per_player: c.char_limit_per_player,
    default_starting_xp: c.default_starting_xp,
    default_starting_gold: c.default_starting_gold,
    signup_requires_approval: c.signup_requires_approval,
    waitlist_policy: c.waitlist_policy,
    player_proposals: c.player_proposals,
    progression: c.progression,
    stat_roll_formula: c.stat_roll_formula,
    hp_rolls: c.hp_rolls,
  });
  const save = useAction(() => api.patch(`/campaigns/${c.id}`, s), [["campaign", c.id], ["campaigns"]]);
  const num = (k: keyof typeof s) => (e: React.ChangeEvent<HTMLInputElement>) => setS({ ...s, [k]: +e.target.value });

  return (
    <section className="card space-y-3">
      <h2 className="text-lg font-semibold">Campaign settings</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          <span className="text-xs font-semibold text-ink-500 uppercase">Name</span>
          <input className="input" value={s.name} onChange={(e) => setS({ ...s, name: e.target.value })} />
        </label>
        <label className="space-y-1 text-sm">
          <span className="text-xs font-semibold text-ink-500 uppercase">Campaign time zone</span>
          <select className="input" value={s.timezone} onChange={(e) => setS({ ...s, timezone: e.target.value })}>
            {[...new Set(["UTC", ...ZONES])].map((z) => (
              <option key={z}>{z}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="block space-y-1 text-sm">
        <span className="text-xs font-semibold text-ink-500 uppercase">Description</span>
        <textarea className="input" value={s.description} onChange={(e) => setS({ ...s, description: e.target.value })} />
      </label>
      <h3 className="pt-2 font-semibold">Characters</h3>
      <label className="block space-y-1 text-sm">
        <span className="text-xs font-semibold text-ink-500 uppercase">Levelling</span>
        <select
          className="input sm:w-96"
          value={s.progression}
          onChange={(e) => setS({ ...s, progression: e.target.value as Campaign["progression"] })}
        >
          <option value="xp">By XP: level comes from experience points</option>
          <option value="milestone">By milestone: DMs hand out levels as rewards</option>
        </select>
        <span className="block text-xs text-ink-500">
          Both XP and milestone levels are always recorded, so you can switch at any time. In milestone mode a character
          starts at the level their starting XP gives.
        </span>
      </label>
      <div className="grid gap-3 text-sm sm:grid-cols-3">
        <label className="space-y-1">
          <span className="text-xs font-semibold text-ink-500 uppercase">Characters per player</span>
          <input className="input" type="number" min={0} value={s.char_limit_per_player} onChange={num("char_limit_per_player")} />
          <span className="text-xs text-ink-500">0 means no limit</span>
        </label>
        <label className="space-y-1">
          <span className="text-xs font-semibold text-ink-500 uppercase">Starting XP</span>
          <input className="input" type="number" min={0} value={s.default_starting_xp} onChange={num("default_starting_xp")} />
        </label>
        <label className="space-y-1">
          <span className="text-xs font-semibold text-ink-500 uppercase">Starting gold</span>
          <input className="input" type="number" min={0} value={s.default_starting_gold} onChange={num("default_starting_gold")} />
        </label>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={s.char_auto_approve} onChange={(e) => setS({ ...s, char_auto_approve: e.target.checked })} />
        Approve new characters automatically
      </label>
      <div className="grid gap-3 text-sm sm:grid-cols-2">
        <label className="space-y-1">
          <span className="text-xs font-semibold text-ink-500 uppercase">Ability score roll</span>
          <input
            className="input font-mono"
            placeholder="Empty: don't roll in Marches"
            maxLength={40}
            value={s.stat_roll_formula}
            onChange={(e) => setS({ ...s, stat_roll_formula: e.target.value })}
          />
          <span className="text-xs text-ink-500">
            Rolled six times, once per character. 4d6kh3 is four d6 keeping the highest three; 3d6 and 2d6+6 work too. Leave
            empty if players use point buy or the standard array.
          </span>
        </label>
        <label className="flex items-start gap-2 pt-5">
          <input type="checkbox" checked={s.hp_rolls} onChange={(e) => setS({ ...s, hp_rolls: e.target.checked })} />
          <span>
            Players roll hit points in Marches for each new level
            <span className="block text-xs text-ink-500">Rolls are posted to Discord when it's linked.</span>
          </span>
        </label>
      </div>
      <h3 className="pt-2 font-semibold">Adventures</h3>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={s.signup_requires_approval}
          onChange={(e) => setS({ ...s, signup_requires_approval: e.target.checked })}
        />
        New adventures need the DM to approve each signup (DMs can change this per adventure)
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={s.player_proposals} onChange={(e) => setS({ ...s, player_proposals: e.target.checked })} />
        Players can propose adventures for a DM to claim
      </label>
      <label className="block space-y-1 text-sm">
        <span className="text-xs font-semibold text-ink-500 uppercase">When a seat opens, promote from the waitlist</span>
        <select className="input sm:w-96" value={s.waitlist_policy} onChange={(e) => setS({ ...s, waitlist_policy: e.target.value as Campaign["waitlist_policy"] })}>
          <option value="fifo">First come, first served</option>
          <option value="fewest_recent">Whoever has played least in the last 30 days</option>
        </select>
      </label>
      <button className="btn btn-primary" onClick={() => save.mutate(undefined)} disabled={save.isPending}>
        Save settings
      </button>
      {save.isSuccess && <span className="ml-2 text-sm text-moss-700">Saved.</span>}
      <ErrorText error={save.error} />
    </section>
  );
}

export function AttributeEditor({ cid }: { cid: string }) {
  const defs = useAttributeDefs(cid).data ?? [];
  const inv = [["attribute-defs", cid]];
  const [n, setN] = useState({ label: "", kind: "text" as AttributeDef["kind"], options: "", required: false, player_editable: true });
  const add = useAction(
    () =>
      api.post(`/campaigns/${cid}/character-attributes`, {
        key: n.label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "field",
        label: n.label,
        kind: n.kind,
        options: n.options.split(",").map((o) => o.trim()).filter(Boolean),
        required: n.required,
        player_editable: n.player_editable,
        position: defs.length,
      }),
    inv,
  );
  const del = useAction((id: string) => api.del(`/character-attributes/${id}`), inv);

  return (
    <section className="card space-y-2">
      <h2 className="text-lg font-semibold">Custom character fields</h2>
      <p className="text-sm text-ink-500">Extra fields every character sheet in Marches will have, such as faction or renown.</p>
      <ul className="divide-y divide-ink-700/10 text-sm">
        {defs.map((d) => (
          <li key={d.id} className="flex items-center gap-2 py-1">
            <span className="flex-1 font-medium">{d.label}</span>
            <span className="text-ink-500">
              {d.kind}
              {d.kind === "select" && `: ${d.options.join(", ")}`}
              {d.required && " · required"}
              {!d.player_editable && " · DM sets"}
            </span>
            <button className="text-blood-600" onClick={() => window.confirm(`Remove "${d.label}"?`) && del.mutate(d.id)} aria-label="Remove field">
              ✕
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input className="input w-40" placeholder="Field name" value={n.label} onChange={(e) => setN({ ...n, label: e.target.value })} />
        <select className="input w-28" value={n.kind} onChange={(e) => setN({ ...n, kind: e.target.value as AttributeDef["kind"] })}>
          <option value="text">Text</option>
          <option value="number">Number</option>
          <option value="select">Choice</option>
          <option value="boolean">Yes/no</option>
        </select>
        {n.kind === "select" && (
          <input className="input w-48" placeholder="Options, comma separated" value={n.options} onChange={(e) => setN({ ...n, options: e.target.value })} />
        )}
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={n.required} onChange={(e) => setN({ ...n, required: e.target.checked })} /> Required
        </label>
        <label className="flex items-center gap-1">
          <input type="checkbox" checked={!n.player_editable} onChange={(e) => setN({ ...n, player_editable: !e.target.checked })} /> DM sets it
        </label>
        <button className="btn" disabled={!n.label.trim()} onClick={() => add.mutate(undefined, { onSuccess: () => setN({ ...n, label: "", options: "" }) })}>
          Add field
        </button>
      </div>
      <ErrorText error={add.error ?? del.error} />
    </section>
  );
}
