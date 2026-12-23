import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { CharStatusBadge, Empty, PageHeader, Portrait, Tabs } from "../components/ui";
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

  const tabs: [Tab, string, number?][] = [
    ["roster", "Active roster"],
    ["mine", "My characters"],
    ...(isDm ? ([["pending", "Awaiting approval", pendingCount]] as [Tab, string, number][]) : []),
    ["past", "Retired and fallen"],
  ];

  return (
    <div className="page">
      <PageHeader
        icon="three-friends"
        title="Characters"
        actions={
          <>
            <a className="btn" href={`/api/campaigns/${c.id}/export/characters.csv`} download title="Download a spreadsheet of the characters you can see">
              Download CSV
            </a>
            <Link className="btn btn-primary" to={`/c/${c.id}/characters/new`}>
              New character
            </Link>
          </>
        }
      >
        Everyone who has walked these roads, and what became of them.
      </PageHeader>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 basis-72">
          <Tabs label="Characters" value={tab} onChange={setTab} tabs={tabs} />
        </div>
        <input className="input sm:w-52" placeholder="Search names…" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {all.isSuccess && list.length === 0 && <Empty icon="three-friends">No characters here yet.</Empty>}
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
    <Link to={`/c/${cid}/characters/${ch.id}`} className="card flex items-center gap-4">
      <Portrait id={ch.portrait_id} name={ch.name} cls={ch.char_class} size={72} />
      <div className="min-w-0 flex-1">
        <h3 className="truncate text-xl leading-tight">{ch.name}</h3>
        <p className="truncate text-sm text-ink-700">{[`Level ${ch.level}`, [ch.ancestry, ch.char_class].filter(Boolean).join(" ")].filter(Boolean).join(" · ")}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-500">
          {ch.status !== "active" && <CharStatusBadge status={ch.status} />}
          {ch.is_placeholder && <span className="badge badge-plain">Placeholder</span>}
          <span>{ch.owner_name ? `Played by ${ch.owner_name}` : "Nobody plays them yet"}</span>
        </div>
      </div>
    </Link>
  );
}
