import { useEffect, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { Composer, EntryCard } from "../components/Journal";
import { Empty } from "../components/ui";
import { useJournal, useMe } from "../lib/queries";
import type { Campaign, JournalEntry } from "../lib/types";

type View = "chronicle" | "review" | "mine" | "dm";

export default function JournalPage() {
  const c = useOutletContext<Campaign>();
  const me = useMe().data!;
  const isDm = c.my_role !== "player";
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") as View) ?? "chronicle";
  const hex = params.get("hex") ?? undefined;
  const [q, setQ] = useState("");
  const composing = params.get("compose") === "1";

  const filter =
    view === "review"
      ? { kind: "recollection", status: "submitted" }
      : view === "dm"
        ? { kind: "dm_private" }
        : {};
  const entries = useJournal(c.id, { ...filter, q: q || undefined, hex_id: hex });

  let list: JournalEntry[] = entries.data ?? [];
  if (view === "chronicle") list = list.filter((e) => e.status === "approved" && e.kind !== "dm_private");
  if (view === "mine") list = list.filter((e) => e.author_id === me.id);

  useEffect(() => {
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, [entries.data]);

  const set = (k: string, v: string | null) => {
    const p = new URLSearchParams(params);
    if (v === null) p.delete(k);
    else p.set(k, v);
    setParams(p);
  };

  const tabs: [View, string][] = [
    ["chronicle", "Chronicle"],
    ["mine", "My notes"],
    ...(isDm ? ([["review", "Awaiting review"], ["dm", "DM only"]] as [View, string][]) : []),
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        {tabs.map(([v, label]) => (
          <button
            key={v}
            className={`btn ${view === v ? "bg-ink-700 text-parchment-50 hover:bg-ink-700" : ""}`}
            onClick={() => set("view", v)}
          >
            {label}
          </button>
        ))}
        <input className="input ml-auto w-48" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} />
        {!composing && (
          <button className="btn btn-primary" onClick={() => set("compose", "1")}>
            New entry
          </button>
        )}
      </div>

      {hex && (
        <p className="text-sm">
          Showing entries linked to one hex.{" "}
          <button className="underline" onClick={() => set("hex", null)}>
            Show all
          </button>
        </p>
      )}

      {composing && (
        <Composer
          cid={c.id}
          isDm={isDm}
          hexIds={hex ? [hex] : []}
          adventureId={params.get("adventure") ?? undefined}
          onDone={() => set("compose", null)}
        />
      )}

      {entries.isSuccess && list.length === 0 && (
        <Empty>{view === "review" ? "Nothing waiting for review." : "No entries here yet."}</Empty>
      )}
      {list.map((e) => (
        <EntryCard key={e.id} e={e} cid={c.id} isDm={isDm} isAdmin={c.my_role === "admin"} myId={me.id} />
      ))}
    </div>
  );
}
