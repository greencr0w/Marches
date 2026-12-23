import { useState } from "react";
import { Link, useOutletContext, useParams } from "react-router-dom";
import { WorldScene } from "../art/HexScene";
import { Empty, ErrorText, PageHeader } from "../components/ui";
import { api, mediaUrl } from "../lib/api";
import { useAction, useAdventures, useHubPages, useHubs, useLeads, useMapView, useMaps, useMembers, useWikiPages } from "../lib/queries";
import type { Campaign, Hub, HubPage, Lead } from "../lib/types";
import { AdventureCard } from "../components/AdventureCard";

const lbl = "text-xs font-semibold text-ink-500 uppercase";

/** Hub towns: players see the ones they've found; DMs see all and decide when each is found. */
export default function HubsPage() {
  const c = useOutletContext<Campaign>();
  const { hubId } = useParams();
  const hubs = useHubs(c.id);
  const isDm = c.my_role !== "player";
  const [adding, setAdding] = useState(false);
  if (hubId) {
    const h = hubs.data?.find((x) => x.id === hubId);
    if (hubs.isSuccess && !h) return <div className="p-8">Hub not found.</div>;
    return h ? <HubView c={c} h={h} /> : <div className="p-8 text-ink-500">Loading…</div>;
  }
  return (
    <div className="page">
      <PageHeader
        icon="medieval-gate"
        title="Hub towns"
        actions={
          isDm && (
            <button className="btn btn-primary" onClick={() => setAdding(true)}>
              New hub
            </button>
          )
        }
      >
        {isDm
          ? "Adventures that start from a hub stay hidden from players until the hub is discovered."
          : "Towns your company has found. Adventures set out from these."}
      </PageHeader>
      {adding && <HubForm c={c} onDone={() => setAdding(false)} />}
      {hubs.isSuccess && hubs.data.length === 0 && <Empty>{isDm ? "No hubs yet." : "No hubs discovered yet."}</Empty>}
      <div className="grid gap-4 sm:grid-cols-2">
        {hubs.data?.map((h) => (
          <Link key={h.id} to={`/c/${c.id}/hubs/${h.id}`} className="card block overflow-hidden p-0">
            <HubPicture c={c} h={h} className="h-28 border-b border-ink-700/15" />
            <div className="p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-xl leading-tight">{h.name}</h3>
                {isDm && !h.discovered && <span className="badge badge-secret">Undiscovered</span>}
              </div>
              <p className="mt-1 line-clamp-2 text-sm text-ink-700">{h.summary}</p>
              <p className="mt-1 text-xs text-ink-500">
                {h.open_adventures} open adventure{h.open_adventures === 1 ? "" : "s"} · {h.known_leads} known lead
                {h.known_leads === 1 ? "" : "s"}
                {h.dms.length > 0 && ` · run by ${h.dms.map((d) => d.name).join(", ")}`}
              </p>
            </div>
          </Link>
        ))}
      </div>
      <LeadsPanel c={c} hubId={null} canAdd={isDm} />
    </div>
  );
}

/** The town's own picture, or the land around it on the campaign map. */
function HubPicture({ c, h, className }: { c: Campaign; h: Hub; className: string }) {
  if (h.image_id) return <img src={mediaUrl(h.image_id)} alt="" className={`block w-full object-cover ${className}`} />;
  return (
    <div className={`overflow-hidden bg-map-bg ${className}`}>
      <WorldScene cid={c.id} hexId={h.discovered ? h.hex_id : null} className="block h-full w-full" />
    </div>
  );
}

function HubView({ c, h }: { c: Campaign; h: Hub }) {
  const [editing, setEditing] = useState(false);
  const advs = useAdventures(c.id, { when: "upcoming", hub_id: h.id });
  const discover = useAction((on: boolean) => api.post(`/hubs/${h.id}/discovery`, { discovered: on }), [["hubs"], ["adventures"]]);
  const remove = useAction(() => api.del(`/hubs/${h.id}`), [["hubs"]]);
  if (editing) return <HubForm c={c} existing={h} onDone={() => setEditing(false)} />;
  return (
    <div className="page">
      <Link to={`/c/${c.id}/hubs`} className="text-sm text-ink-500 hover:underline">
        ← All hubs
      </Link>
      <section className="card overflow-hidden p-0">
        <HubPicture c={c} h={h} className="h-44 border-b border-ink-700/15 sm:h-56" />
        <div className="space-y-2.5 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-4xl leading-tight">{h.name}</h1>
            {!h.discovered && <span className="badge badge-secret">Undiscovered: hidden from players</span>}
          </div>
          <div className="flex flex-wrap gap-x-4 text-sm text-ink-700">
            {h.hex_label && (
              <Link className="underline" to={`/c/${c.id}/map`}>
                On the map at {h.hex_label}
              </Link>
            )}
            {h.dms.length > 0 && <span>Hub DMs: {h.dms.map((d) => d.name).join(", ")}</span>}
            {h.wiki_page_id && (
              <Link className="underline" to={`/c/${c.id}/wiki/${h.wiki_page_id}`}>
                Wiki: {h.wiki_page_title}
              </Link>
            )}
            <Link className="underline" to={`/c/${c.id}/market?hub=${h.id}`}>
              Shops here
            </Link>
          </div>
          {h.summary && <div className="pt-2 font-serif whitespace-pre-wrap">{h.summary}</div>}
          {h.dm_notes && (
            <div className="dm-only text-sm">
              <span className={lbl}>DM notes</span>
              <div className="whitespace-pre-wrap">{h.dm_notes}</div>
            </div>
          )}
          {h.can_manage && (
            <div className="flex flex-wrap items-center gap-2 pt-2">
              <button className="btn" onClick={() => setEditing(true)}>
                Edit
              </button>
              <button className={`btn ${h.discovered ? "" : "btn-primary"}`} onClick={() => discover.mutate(!h.discovered)}>
                {h.discovered ? "Hide from players again" : "Mark discovered"}
              </button>
              <button
                className="btn btn-danger"
                onClick={() => confirm(`Delete ${h.name}?`) && remove.mutate(undefined, { onSuccess: () => history.back() })}
              >
                Delete
              </button>
              {!h.discovered && h.discover_with_hex && h.hex_id && (
                <span className="text-xs text-ink-500">Found automatically when its hex is revealed.</span>
              )}
              <ErrorText error={discover.error ?? remove.error} />
            </div>
          )}
        </div>
      </section>
      <section className="space-y-2">
        <h2 className="text-xl">Adventures from here</h2>
        {advs.isSuccess && advs.data.length === 0 && <Empty>Nothing on the board right now.</Empty>}
        {advs.data?.map((a) => (
          <AdventureCard key={a.id} a={a} cid={c.id} />
        ))}
      </section>
      <LeadsPanel c={c} hubId={h.id} canAdd={h.can_manage} />
      <HubWiki c={c} h={h} />
    </div>
  );
}

function HubForm({ c, existing, onDone }: { c: Campaign; existing?: Hub; onDone: () => void }) {
  const mapId = useMaps(c.id).data?.[0]?.id;
  const cells = (useMapView(mapId, false).data?.cells ?? []).filter((x) => x.label).sort((x, y) => x.label.localeCompare(y.label));
  const members = (useMembers(c.id).data ?? []).filter((m) => m.role !== "player");
  const [f, setF] = useState({
    name: existing?.name ?? "",
    summary: existing?.summary ?? "",
    dm_notes: existing?.dm_notes ?? "",
    hex_id: existing?.hex_id ?? "",
    discover_with_hex: existing?.discover_with_hex ?? true,
    discovered: false,
    wiki_page_id: existing?.wiki_page_id ?? "",
  });
  const pages = useWikiPages(c.id).data ?? [];
  const places = [...pages].sort((x, y) => Number(y.page_type === "place") - Number(x.page_type === "place") || x.title.localeCompare(y.title));
  const [dms, setDms] = useState<string[]>(existing?.dms.map((d) => d.user_id) ?? []);
  const save = useAction(async () => {
    const body = { ...f, hex_id: f.hex_id || null, wiki_page_id: f.wiki_page_id || null };
    if (!existing) return api.post<Hub>(`/campaigns/${c.id}/hubs`, body);
    const { discovered: _, ...patch } = body;
    await api.patch<Hub>(`/hubs/${existing.id}`, patch);
    if (c.my_role === "admin") await api.put(`/hubs/${existing.id}/dms`, { user_ids: dms });
  }, [["hubs"], ["adventures"]]);
  const field = "block space-y-1 text-sm";
  return (
    <div className="page-narrow">
      <div className="card space-y-3">
        <h2 className="text-xl font-bold">{existing ? `Edit ${existing.name}` : "New hub"}</h2>
        <label className={field}>
          <span className={lbl}>Name</span>
          <input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Brindlemark" />
        </label>
        <label className={field}>
          <span className={lbl}>What players see</span>
          <textarea className="input min-h-24 font-serif" value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} />
        </label>
        <label className={field}>
          <span className={lbl}>DM notes</span>
          <textarea className="input min-h-16" value={f.dm_notes} onChange={(e) => setF({ ...f, dm_notes: e.target.value })} />
        </label>
        <label className={field}>
          <span className={lbl}>Hex on the map</span>
          <select className="input" value={f.hex_id} onChange={(e) => setF({ ...f, hex_id: e.target.value })}>
            <option value="">—</option>
            {cells.map((x) => (
              <option key={x.id} value={x.id}>
                {x.label}
              </option>
            ))}
          </select>
        </label>
        <label className={field}>
          <span className={lbl}>Wiki page for this town</span>
          <select className="input" value={f.wiki_page_id} onChange={(e) => setF({ ...f, wiki_page_id: e.target.value })}>
            <option value="">—</option>
            {places.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
                {p.page_type === "place" ? "" : ` (${p.page_type})`}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.discover_with_hex} onChange={(e) => setF({ ...f, discover_with_hex: e.target.checked })} />
          Discover it automatically when its hex is revealed
        </label>
        {!existing && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.discovered} onChange={(e) => setF({ ...f, discovered: e.target.checked })} />
            Players already know this town
          </label>
        )}
        {existing && c.my_role === "admin" && (
          <fieldset className="space-y-1 text-sm">
            <legend className={lbl}>Hub DMs (own its quests and rumours)</legend>
            {members.map((m) => (
              <label key={m.user_id} className="mr-3 inline-flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={dms.includes(m.user_id)}
                  onChange={(e) => setDms(e.target.checked ? [...dms, m.user_id] : dms.filter((d) => d !== m.user_id))}
                />
                {m.display_name}
              </label>
            ))}
          </fieldset>
        )}
        <div className="flex gap-2">
          <button className="btn btn-primary" disabled={!f.name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
            Save
          </button>
          <button className="btn" onClick={onDone}>
            Cancel
          </button>
        </div>
        <ErrorText error={save.error} />
      </div>
    </div>
  );
}

function LeadsPanel({ c, hubId, canAdd }: { c: Campaign; hubId: string | null; canAdd: boolean }) {
  const all = useLeads(c.id, hubId ? { hub_id: hubId } : {});
  const leads = (all.data ?? []).filter((x) => hubId || !x.hub_id);
  const [adding, setAdding] = useState<"quest" | "rumour" | null>(null);
  if (!canAdd && leads.length === 0) return null;
  return (
    <section className="space-y-2">
      <div className="flex items-center gap-2">
        <h2 className="text-xl">{hubId ? "Quests and rumours" : "Quests and rumours from the wider marches"}</h2>
        <span className="flex-1" />
        {canAdd && (
          <>
            <button className="btn" onClick={() => setAdding("rumour")}>
              Add rumour
            </button>
            <button className="btn" onClick={() => setAdding("quest")}>
              Add quest
            </button>
          </>
        )}
      </div>
      {adding && <LeadForm c={c} kind={adding} hubId={hubId} onDone={() => setAdding(null)} />}
      {leads.length === 0 && !adding && <Empty>None yet.</Empty>}
      {leads.map((x) => (
        <LeadRow key={x.id} x={x} />
      ))}
    </section>
  );
}

const QUEST_STATUS: Record<string, string> = { open: "Open", completed: "Completed", failed: "Failed" };

function LeadRow({ x }: { x: Lead }) {
  const patch = useAction((b: Record<string, unknown>) => api.patch(`/leads/${x.id}`, b), [["hubs"], ["adventures"]]);
  const remove = useAction(() => api.del(`/leads/${x.id}`), [["hubs"]]);
  return (
    <div className="card space-y-1">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="badge badge-plain">{x.kind === "quest" ? "Quest" : "Rumour"}</span>
        <h3 className="font-semibold">{x.title}</h3>
        {x.kind === "quest" && x.status !== "open" && <span className="badge badge-plain">{QUEST_STATUS[x.status]}</span>}
        {!x.known && <span className="badge badge-secret">Secret</span>}
      </div>
      {x.body && <p className="font-serif text-sm whitespace-pre-wrap">{x.body}</p>}
      {x.dm_notes && <p className="text-xs text-ink-500 whitespace-pre-wrap">DM: {x.dm_notes}</p>}
      {x.can_manage && (
        <div className="flex flex-wrap gap-2 pt-1 text-sm">
          <button className="btn" onClick={() => patch.mutate({ known: !x.known })}>
            {x.known ? "Make secret" : "Players learn this"}
          </button>
          {x.kind === "quest" && (
            <select className="input w-36" value={x.status} onChange={(e) => patch.mutate({ status: e.target.value })}>
              {Object.entries(QUEST_STATUS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          )}
          <button className="btn btn-danger" onClick={() => confirm(`Delete “${x.title}”?`) && remove.mutate()}>
            Delete
          </button>
          <ErrorText error={patch.error ?? remove.error} />
        </div>
      )}
    </div>
  );
}

function LeadForm({ c, kind, hubId, onDone }: { c: Campaign; kind: "quest" | "rumour"; hubId: string | null; onDone: () => void }) {
  const [f, setF] = useState({ title: "", body: "", dm_notes: "", known: false });
  const save = useAction(() => api.post(`/campaigns/${c.id}/leads`, { ...f, kind, hub_id: hubId }), [["hubs"], ["adventures"]]);
  return (
    <div className="card space-y-2">
      <input className="input" placeholder={kind === "quest" ? "Find the lost caravan" : "Lights in the Witchwood"} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      <textarea className="input min-h-16 font-serif" placeholder="What players hear" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
      <textarea className="input min-h-12 text-sm" placeholder="DM notes" value={f.dm_notes} onChange={(e) => setF({ ...f, dm_notes: e.target.value })} />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={f.known} onChange={(e) => setF({ ...f, known: e.target.checked })} />
        Players already know this
      </label>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!f.title.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
          Add {kind}
        </button>
        <button className="btn" onClick={onDone}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </div>
  );
}

const RELATION: Record<HubPage["relation"], string> = {
  hub: "About this town",
  links_from_hub: "Mentioned on its page",
  about_hub: "Mentions this town",
  about_hex: "On the same hex",
};

const TYPE_LABEL: Record<string, string> = { npc: "NPC", place: "Place", faction: "Faction", item: "Item", lore: "Lore", folder: "Folder", timeline: "Timeline" };

/** Wiki pages tied to the hub: its own page, the NPCs and factions it mentions, pages about it. */
function HubWiki({ c, h }: { c: Campaign; h: Hub }) {
  const pages = useHubPages(c.id, h.id).data ?? [];
  if (pages.length === 0 && !h.can_manage) return null;
  return (
    <section className="space-y-2">
      <h2 className="text-xl">In the wiki</h2>
      {pages.length === 0 && (
        <Empty>
          No wiki pages yet. Choose this town's page under Edit, or link pages to it with [[{h.wiki_page_title ?? h.name}]].
        </Empty>
      )}
      <div className="grid gap-2 sm:grid-cols-2">
        {pages.map((p) => (
          <Link key={p.id} to={`/c/${c.id}/wiki/${p.id}`} className="card block">
            <div className="flex flex-wrap items-baseline gap-2">
              <span className="badge badge-plain">{TYPE_LABEL[p.page_type] ?? p.page_type}</span>
              <span className="font-semibold">{p.title}</span>
            </div>
            {p.summary && <p className="mt-1 line-clamp-2 text-sm text-ink-700">{p.summary}</p>}
            <p className="mt-1 text-xs text-ink-500">{RELATION[p.relation]}</p>
          </Link>
        ))}
      </div>
    </section>
  );
}
