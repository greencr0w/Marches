import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useAvailability } from "../lib/queries";
import { WEEKDAYS } from "../lib/time";
import type { Campaign } from "../lib/types";

const HOURS = Array.from({ length: 24 }, (_, h) => h);

export default function AvailabilityPage() {
  const c = useOutletContext<Campaign>();
  const q = useAvailability(c.id);
  const [mine, setMine] = useState<Set<number>>(new Set());
  const [dirty, setDirty] = useState(false);
  const [painting, setPainting] = useState<null | boolean>(null);
  useEffect(() => {
    if (q.data && !dirty) setMine(new Set(q.data.mine));
  }, [q.data, dirty]);
  const save = useAction(() => api.put(`/campaigns/${c.id}/availability`, { slots: [...mine] }), [["availability", c.id]]);

  if (!q.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const max = Math.max(1, ...q.data.heatmap);
  const toggle = (slot: number, on: boolean) => {
    const n = new Set(mine);
    if (on) n.add(slot);
    else n.delete(slot);
    setMine(n);
    setDirty(true);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-3 p-4" onPointerUp={() => setPainting(null)}>
      <h1 className="text-2xl font-bold">When can people play?</h1>
      <p className="text-sm text-ink-700">
        Mark the hours you're usually free ({c.timezone} time). Darker cells mean more of the {q.data.respondents} people who answered are free then;
        your own hours have a green outline. Click and drag to paint.
      </p>
      <div className="overflow-x-auto">
        <table className="border-separate border-spacing-0.5 text-xs select-none">
          <thead>
            <tr>
              <th />
              {HOURS.map((h) => (
                <th key={h} className="w-7 font-normal text-ink-500">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {WEEKDAYS.map((d, wd) => (
              <tr key={d}>
                <th className="pr-2 text-right font-medium">{d}</th>
                {HOURS.map((h) => {
                  const slot = wd * 24 + h;
                  const n = q.data.heatmap[slot] - (q.data.mine.includes(slot) ? 1 : 0) + (mine.has(slot) ? 1 : 0);
                  return (
                    <td
                      key={h}
                      title={`${d} ${h}:00 · ${n} free`}
                      className={`h-7 w-7 cursor-pointer rounded-sm ${mine.has(slot) ? "ring-2 ring-moss-600" : ""}`}
                      style={{
                        background: n
                          ? `color-mix(in oklab, var(--th-a600) ${Math.round(15 + (75 * n) / max)}%, var(--th-s200))`
                          : "var(--th-s200)",
                      }}
                      onPointerDown={() => {
                        const on = !mine.has(slot);
                        setPainting(on);
                        toggle(slot, on);
                      }}
                      onPointerEnter={() => painting !== null && toggle(slot, painting)}
                    />
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button className="btn btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => setDirty(false) })}>
        Save my hours
      </button>
      <ErrorText error={save.error} />
    </div>
  );
}
