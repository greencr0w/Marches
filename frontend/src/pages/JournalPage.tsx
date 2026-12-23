import { useEffect, useState } from "react";
import { useOutletContext, useSearchParams } from "react-router-dom";
import { Composer, EntryCard } from "../components/Journal";
import { Empty, PageHeader, Tabs } from "../components/ui";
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
    <div className="page-narrow">
      <PageHeader
        icon="quill-ink"
        title="Chronicle"
        actions={
          !composing && (
            <button className="btn btn-primary" onClick={() => set("compose", "1")}>
              New entry
            </button>
          )
        }
      >
        What happened, as the DMs record it and as the players remember it.
      </PageHeader>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 basis-72">
          <Tabs label="Chronicle" value={view} onChange={(v) => set("view", v)} tabs={tabs} />
        </div>
        <input className="input sm:w-52" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} />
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
        <Empty icon="quill-ink">{view === "review" ? "Nothing waiting for review." : "No entries here yet."}</Empty>
      )}
      {/* A line down the page with a mark per entry, so it reads as one story in order. */}
      <ol className="space-y-4 sm:border-l-2 sm:border-ink-700/20 sm:pl-7">
        {list.map((e) => (
          <li key={e.id} className="relative">
            <span aria-hidden className={`hex absolute top-5 -left-[2.32rem] hidden h-4 w-3.5 sm:block ${e.kind === "official" ? "bg-moss-600" : "bg-ink-500"}`} />
            <EntryCard e={e} cid={c.id} isDm={isDm} isAdmin={c.my_role === "admin"} myId={me.id} />
          </li>
        ))}
      </ol>
    </div>
  );
}
