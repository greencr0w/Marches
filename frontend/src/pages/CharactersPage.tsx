import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { CharStatusBadge, Empty, Portrait } from "../components/ui";
import { useCharacters, useMe } from "../lib/queries";
import type { Campaign, Character } from "../lib/types";

type Tab = "roster" | "mine" | "pending" | "past";

export default function CharactersPage() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const me = useMe().data!;
  const [tab, setTab] = useState<Tab>("roster");
  const [q, setQ] = useState("");
  const all = useCharacters(c.id, { q: q || undefined });
  const list = (all.data ?? []).filter((ch) => {
    if (tab === "roster") return ch.status === "active";
    if (tab === "mine") return ch.owner_id === me.id;
    if (tab === "pending") return ch.status === "pending";
    return ["retired", "deceased", "missing"].includes(ch.status);
  });
  const pendingCount = all.data?.filter((ch) => ch.status === "pending").length ?? 0;

  const tabs: [Tab, string][] = [
    ["roster", "Active roster"],
    ["mine", "My characters"],
    ...(isDm ? ([["pending", `Awaiting approval${pendingCount ? ` (${pendingCount})` : ""}`]] as [Tab, string][]) : []),
    ["past", "Retired and fallen"],
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        {tabs.map(([t, label]) => (
          <button key={t} className={`btn ${tab === t ? "bg-ink-700 text-parchment-50 hover:bg-ink-700" : ""}`} onClick={() => setTab(t)}>
            {label}
          </button>
        ))}
        <input className="input ml-auto w-44" placeholder="Search names…" value={q} onChange={(e) => setQ(e.target.value)} />
        <a className="btn" href={`/api/campaigns/${c.id}/export/characters.csv`} download title="Download a spreadsheet of the characters you can see">
          Download CSV
        </a>
        <Link className="btn btn-primary" to={`/c/${c.id}/characters/new`}>
          New character
        </Link>
      </div>
      {all.isSuccess && list.length === 0 && <Empty>No characters here yet.</Empty>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((ch) => (
          <CharacterCard key={ch.id} ch={ch} cid={c.id} />
        ))}
      </div>
    </div>
  );
}

function CharacterCard({ ch, cid }: { ch: Character; cid: string }) {
  return (
    <Link to={`/c/${cid}/characters/${ch.id}`} className="card flex gap-3 hover:border-moss-600">
      <Portrait id={ch.portrait_id} name={ch.name} size={56} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <h3 className="truncate text-lg font-semibold">{ch.name}</h3>
          <span className="text-sm text-ink-500">Lv {ch.level}</span>
        </div>
        <p className="truncate text-sm text-ink-700">{[ch.ancestry, ch.char_class].filter(Boolean).join(" · ") || "—"}</p>
        <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-ink-500">
          <CharStatusBadge status={ch.status} />
          {ch.is_placeholder && <span className="badge bg-parchment-200">Placeholder</span>}
          <span>{ch.owner_name ?? "Unassigned"}</span>
        </div>
      </div>
    </Link>
  );
}
