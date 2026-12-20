import { useState } from "react";
import { api } from "../lib/api";
import { useAdventures, useCharacters } from "../lib/queries";
import type { Adventure } from "../lib/types";

/** DMs pick which characters know about a page or a map marker, one by one or a whole party. */
export function KnownByPicker({ cid, value, onChange }: { cid: string; value: string[]; onChange: (ids: string[]) => void }) {
  const chars = (useCharacters(cid, { status: "active" }).data ?? []).filter((x) => !x.is_placeholder || value.includes(x.id));
  const advs = useAdventures(cid, { when: "all" }).data ?? [];
  const [busy, setBusy] = useState(false);
  const addParty = async (id: string) => {
    if (!id) return;
    setBusy(true);
    try {
      const a = await api.get<Adventure>(`/adventures/${id}`);
      const party = (a.signups ?? []).filter((s) => s.status === "confirmed" || s.status === "attended").map((s) => s.character_id);
      onChange([...new Set([...value, ...party])]);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-1 rounded border border-ink-700/20 p-2 text-sm">
      <div className="text-xs text-ink-500">Who knows about it (their players are told when you save)</div>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {chars.map((x) => (
          <label key={x.id} className="inline-flex items-center gap-1">
            <input type="checkbox" checked={value.includes(x.id)} onChange={(e) => onChange(e.target.checked ? [...value, x.id] : value.filter((i) => i !== x.id))} />
            {x.name}
          </label>
        ))}
      </div>
      <select className="input py-0.5 text-xs" aria-label="Add a party" value="" disabled={busy} onChange={(e) => addParty(e.target.value)}>
        <option value="">Add everyone from an adventure…</option>
        {advs.map((a) => (
          <option key={a.id} value={a.id}>
            {a.title}
          </option>
        ))}
      </select>
    </div>
  );
}
