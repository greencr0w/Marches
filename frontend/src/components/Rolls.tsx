import { GameIconSvg } from "../art/MapArt";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Character } from "../lib/types";
import { ErrorText } from "./ui";

interface StatSet {
  dice: number[];
  kept: number[];
  total: number;
}

export interface Roll {
  id: string;
  character_id: string;
  kind: "stats" | "hp";
  level: number;
  formula: string;
  detail: { sets?: StatSet[]; class?: string; die?: number; roll?: number; bonus?: number };
  total: number;
  created_at: string;
  rolled_by: string | null;
  voided_at: string | null;
  void_reason: string;
}

interface Rolls {
  rolls: Roll[];
  stat_formula: string;
  hp_rolls: boolean;
  level: number;
  classes: { name: string; die: number | null }[];
  can_roll: boolean;
  can_void: boolean;
}

/** Dice in the order rolled, with the dropped ones struck through. */
function DiceLine({ s }: { s: StatSet }) {
  const left = [...s.kept];
  return (
    <span className="font-mono text-xs text-ink-500">
      [
      {s.dice.map((d, i) => {
        const k = left.indexOf(d);
        const kept = k >= 0;
        if (kept) left.splice(k, 1);
        return (
          <span key={i}>
            {i > 0 && ", "}
            {kept ? d : <s className="opacity-60">{d}</s>}
          </span>
        );
      })}
      ]
    </span>
  );
}

function VoidButton({ r, inv }: { r: Roll; inv: unknown[][] }) {
  const v = useAction((reason: string) => api.post(`/rolls/${r.id}/void`, { reason }), inv);
  return (
    <>
      <button
        className="text-xs text-blood-600 underline"
        onClick={() => {
          const reason = prompt("Void this roll so the player can roll again. Reason (shown to the table):");
          if (reason !== null) v.mutate(reason);
        }}
      >
        Void
      </button>
      <ErrorText error={v.error} />
    </>
  );
}

function Voided({ r }: { r: Roll }) {
  if (!r.voided_at) return null;
  return (
    <span className="badge badge-plain" title={r.void_reason || undefined}>
      Voided{r.void_reason ? `: ${r.void_reason}` : ""}
    </span>
  );
}

/** Rolls made in Marches: ability scores once, hit points once per level. Posted to Discord when linked. */
export function RollsPanel({ ch }: { ch: Character }) {
  const key = ["characters", "rolls", ch.id];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<Rolls>(`/characters/${ch.id}/rolls`) });
  const inv = [key];
  const stats = useAction(() => api.post<Roll>(`/characters/${ch.id}/rolls/stats`), inv);
  const [cls, setCls] = useState("");
  const [die, setDie] = useState(8);
  const [bonus, setBonus] = useState(0);
  const hp = useAction(
    (level: number) => api.post<Roll>(`/characters/${ch.id}/rolls/hp`, { level, class_name: cls, die, bonus }),
    inv,
  );
  const d = q.data;
  if (!d) return null;
  if (!d.stat_formula && !d.hp_rolls && d.rolls.length === 0) return null;

  const statRolls = d.rolls.filter((r) => r.kind === "stats");
  const liveStats = statRolls.find((r) => !r.voided_at);
  const hpRolls = d.rolls.filter((r) => r.kind === "hp");
  const liveHp = new Map(hpRolls.filter((r) => !r.voided_at).map((r) => [r.level, r]));
  const nextLevel = Array.from({ length: Math.max(0, d.level - 1) }, (_, i) => i + 2).find((l) => !liveHp.has(l));
  const chosen = d.classes.find((c) => c.name === cls) ?? (d.classes.length === 1 ? d.classes[0] : undefined);
  const needsDie = !chosen?.die;
  const hpTotal = [...liveHp.values()].reduce((a, r) => a + r.total, 0);

  return (
    <section className="card space-y-3">
      <h2 className="text-xl">Rolls</h2>
      <p className="text-xs text-ink-500">
        Rolled here so the whole table can trust them. Each roll is kept on record and posted to Discord when the campaign is
        linked. A DM can void a roll to let the player roll again.
      </p>

      {(d.stat_formula || statRolls.length > 0) && (
        <div className="space-y-1">
          <h3 className="font-semibold">Ability scores {d.stat_formula && <span className="font-normal text-ink-500">({d.stat_formula}, six times)</span>}</h3>
          {statRolls.map((r) => (
            <div key={r.id} className={`space-y-1 rounded border border-ink-700/20 p-2 ${r.voided_at ? "opacity-60" : ""}`}>
              <ul className="grid grid-cols-3 gap-2 sm:grid-cols-6" aria-label="Ability score rolls">
                {r.detail.sets?.map((s, i) => (
                  <li key={i} className="rounded bg-parchment-200 p-1 text-center">
                    <div className="font-display text-2xl font-bold">{s.total}</div>
                    <DiceLine s={s} />
                  </li>
                ))}
              </ul>
              <p className="flex flex-wrap items-center gap-2 text-xs text-ink-500">
                Total {r.total} · {fmtDateTime(r.created_at)}
                {r.rolled_by && ` · rolled by ${r.rolled_by}`}
                <Voided r={r} />
                {d.can_void && !r.voided_at && <VoidButton r={r} inv={inv} />}
              </p>
            </div>
          ))}
          {d.can_roll && d.stat_formula && !liveStats && (
            <button
              className="btn btn-primary"
              disabled={stats.isPending}
              onClick={() => confirm("Roll ability scores now? You get one roll, and the table will see it.") && stats.mutate(undefined)}
            >
              <GameIconSvg name="rolling-dices" className="h-4 w-4" />
              Roll ability scores
            </button>
          )}
          <ErrorText error={stats.error} />
        </div>
      )}

      {(d.hp_rolls || hpRolls.length > 0) && (
        <div className="space-y-1">
          <h3 className="font-semibold">
            Hit points by level {liveHp.size > 0 && <span className="font-normal text-ink-500">({hpTotal} HP rolled so far)</span>}
          </h3>
          {hpRolls.length > 0 && (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-500">
                <tr>
                  <th className="py-1">Level</th>
                  <th>Class</th>
                  <th>Roll</th>
                  <th>HP</th>
                  <th className="sr-only">Notes</th>
                </tr>
              </thead>
              <tbody>
                {[...hpRolls].sort((a, b) => a.level - b.level).map((r) => (
                  <tr key={r.id} className={`border-t border-ink-700/10 ${r.voided_at ? "opacity-60" : ""}`}>
                    <td className="py-1">{r.level}</td>
                    <td>{r.detail.class || "—"}</td>
                    <td className="font-mono text-xs">
                      d{r.detail.die} → {r.detail.roll}
                      {r.detail.bonus ? ` ${r.detail.bonus > 0 ? "+" : ""}${r.detail.bonus}` : ""}
                    </td>
                    <td className="font-bold">{r.total}</td>
                    <td className="space-x-2 text-right">
                      <Voided r={r} />
                      {d.can_void && !r.voided_at && <VoidButton r={r} inv={inv} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {d.can_roll && d.hp_rolls && nextLevel && (
            <div className="flex flex-wrap items-end gap-2 text-sm">
              {d.classes.length > 1 && (
                <label className="space-y-1">
                  <span className="block">Class</span>
                  <select className="input w-auto" value={cls} onChange={(e) => setCls(e.target.value)}>
                    <option value="">Pick one…</option>
                    {d.classes.map((c) => (
                      <option key={c.name} value={c.name}>
                        {c.name}
                        {c.die ? ` (d${c.die})` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {needsDie && (d.classes.length <= 1 || cls) && (
                <label className="space-y-1">
                  <span className="block">Hit die</span>
                  <select className="input w-auto" value={die} onChange={(e) => setDie(+e.target.value)}>
                    {[6, 8, 10, 12].map((x) => (
                      <option key={x} value={x}>
                        d{x}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="space-y-1">
                <span className="block">Bonus (Con modifier)</span>
                <input className="input w-20" type="number" min={-5} max={20} value={bonus} onChange={(e) => setBonus(+e.target.value)} />
              </label>
              <button
                className="btn btn-primary"
                disabled={hp.isPending || (d.classes.length > 1 && !cls)}
                onClick={() => hp.mutate(nextLevel)}
              >
                <GameIconSvg name="rolling-dices" className="h-4 w-4" />
                Roll HP for level {nextLevel}
                {chosen?.die ? ` (d${chosen.die})` : ""}
              </button>
            </div>
          )}
          {d.hp_rolls && hpRolls.length === 0 && !nextLevel && (
            <p className="text-sm text-ink-500 italic">Hit points are rolled from level 2.</p>
          )}
          <ErrorText error={hp.error} />
        </div>
      )}
    </section>
  );
}
