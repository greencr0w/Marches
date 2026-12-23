import { KnownByPicker } from "../components/KnownBy";
import { SaveAsTemplate, TemplateList, TemplatePicker, useWikiTemplates } from "../components/WikiTemplates";
import { WorldDatePicker, useWorldCalendar } from "./WorldCalendarPage";
import { dayLabel } from "../lib/worldcal";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import WikiText from "../components/WikiText";
import { HexEmblem } from "../art/HexScene";
import { WIKI_ICONS } from "../art/uiIcons";
import { Empty, ErrorText, PageHeader, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { type DiffLine, diffLines } from "../lib/diff";
import { forceLayout } from "../lib/layout";
import {
  useAction,
  useMapView,
  useMarkersLinkingTo,
  useMaps,
  useWikiCategories,
  useWikiGraph,
  useWikiPage,
  useWikiPages,
  useWikiRevision,
  useWikiRevisions,
} from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign, WikiEvent, WikiPage, WikiPageType, WikiRevision, WikiSummary, WikiTemplate, WikiVisibility } from "../lib/types";

export const PAGE_TYPES: [WikiPageType, string][] = [
  ["npc", "NPC"],
  ["place", "Place"],
  ["faction", "Faction"],
  ["item", "Item"],
  ["lore", "Lore"],
  ["timeline", "Timeline"],
  ["folder", "Folder"],
];
const TYPE_LABEL = Object.fromEntries(PAGE_TYPES) as Record<WikiPageType, string>;

const VIS: [WikiVisibility, string, string][] = [
  ["draft", "Draft", "Only you can see it until you publish it."],
  ["dm", "DM only", "DMs and admins only. Players never see it, its title or links to it."],
  ["players", "Players", "Everyone in the campaign. The DM notes box stays hidden from players."],
  ["known", "Some characters", "Only the characters who found or heard of it, and DMs. Links to it read as plain text to everyone else."],
];

export function TypeBadge({ t }: { t: WikiPageType }) {
  return <span className="badge badge-plain">{TYPE_LABEL[t]}</span>;
}

export function VisBadge({ v }: { v: WikiVisibility }) {
  if (v === "players") return null;
  if (v === "known") return <span className="badge badge-ok">Known to some</span>;
  return v === "dm" ? (
    <span className="badge badge-secret">DM only</span>
  ) : (
    <span className="badge badge-plain">Draft</span>
  );
}

// ------------------------------------------------------------------ index

interface Node {
  p: WikiSummary;
  kids: Node[];
}

function tree(pages: WikiSummary[]): Node[] {
  const byId = new Map(pages.map((p) => [p.id, { p, kids: [] as Node[] }]));
  const roots: Node[] = [];
  for (const n of byId.values()) {
    const parent = n.p.parent_id ? byId.get(n.p.parent_id) : undefined;
    (parent ? parent.kids : roots).push(n);
  }
  const sort = (ns: Node[]) => {
    ns.sort((a, b) => (a.p.page_type === "folder" ? 0 : 1) - (b.p.page_type === "folder" ? 0 : 1) || a.p.title.localeCompare(b.p.title));
    ns.forEach((n) => sort(n.kids));
    return ns;
  };
  return sort(roots);
}

function Row({ p, cid }: { p: WikiSummary; cid: string }) {
  return (
    <Link to={`/c/${cid}/wiki/${p.id}`} className="flex items-center gap-3 rounded-md px-2 py-2 hover:bg-parchment-200">
      <HexEmblem icon={WIKI_ICONS[p.page_type]} size={36} className="bg-parchment-300 text-ink-700" />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-2">
          <span className="font-display text-lg leading-snug">{p.title}</span>
          <span className="text-xs text-ink-500">{[TYPE_LABEL[p.page_type], p.category].filter(Boolean).join(" · ")}</span>
          <VisBadge v={p.visibility} />
        </span>
        {p.summary && <span className="block truncate text-sm text-ink-700">{p.summary}</span>}
      </span>
    </Link>
  );
}

function TreeView({ nodes, cid, depth = 0 }: { nodes: Node[]; cid: string; depth?: number }) {
  return (
    <ul className={depth ? "ml-4 border-l border-ink-700/10 pl-2" : ""}>
      {nodes.map((n) => (
        <li key={n.p.id}>
          <Row p={n.p} cid={cid} />
          {n.kids.length > 0 && <TreeView nodes={n.kids} cid={cid} depth={depth + 1} />}
        </li>
      ))}
    </ul>
  );
}

export function WikiIndex() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const type = params.get("type") ?? "";
  const category = params.get("category") ?? "";
  const [text, setText] = useState(q);
  const filtered = !!(q || type || category);
  const pages = useWikiPages(c.id, { q: q || undefined, page_type: type || undefined, category: category || undefined });
  const categories = useWikiCategories(c.id);
  const set = (k: string, v: string) => {
    const p = new URLSearchParams(params);
    if (v) p.set(k, v);
    else p.delete(k);
    setParams(p, { replace: true });
  };

  return (
    <div className="page">
      <PageHeader
        icon="open-book"
        title="World wiki"
        actions={
          <>
            <Link className="btn" to={`/c/${c.id}/wiki/graph`}>
              Connections
            </Link>
            <a
              className="btn"
              href={`/api/campaigns/${c.id}/export/vault.zip`}
              download
              title="Download the wiki and chronicle as Markdown files you can open in Obsidian (only what you can see)"
            >
              Export
            </a>
            {isDm && (
              <Link className="btn btn-primary" to={`/c/${c.id}/wiki/new`}>
                New page
              </Link>
            )}
          </>
        }
      >
        People, places and old stories, linked to each other.
      </PageHeader>
      <form
        role="search"
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          set("q", text.trim());
        }}
      >
        <input className="input max-w-md" placeholder="Search the wiki…" aria-label="Search the wiki" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn">Search</button>
      </form>
      {isDm && <TemplateList cid={c.id} />}
      <div className="flex flex-wrap items-center gap-1 text-sm">
        <div className="min-w-0 flex-1 basis-72">
          <Tabs
            label="Page type"
            value={type}
            onChange={(t) => set("type", t)}
            tabs={[["", "All"], ...(PAGE_TYPES.filter(([t]) => t !== "folder") as [string, string][])]}
          />
        </div>
        {(categories.data?.length ?? 0) > 0 && (
          <select className="input ml-auto w-auto" aria-label="Category" value={category} onChange={(e) => set("category", e.target.value)}>
            <option value="">Any category</option>
            {categories.data!.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        )}
      </div>
      {q && (
        <p className="text-sm">
          Results for “{q}”.{" "}
          <button
            className="underline"
            onClick={() => {
              setText("");
              set("q", "");
            }}
          >
            Clear search
          </button>
        </p>
      )}
      <ErrorText error={pages.error} />
      {pages.isSuccess && pages.data.length === 0 && (
        <Empty>{filtered ? "Nothing matches." : isDm ? "No pages yet. Start with a place or an NPC." : "The DMs haven't shared any pages yet."}</Empty>
      )}
      {pages.data && pages.data.length > 0 && (
        <div className="card p-2 sm:p-3">
          {filtered ? (
            <ul>
              {pages.data.map((p) => (
                <li key={p.id}>
                  <Row p={p} cid={c.id} />
                </li>
              ))}
            </ul>
          ) : (
            <TreeView nodes={tree(pages.data)} cid={c.id} />
          )}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ one page

export function WikiView() {
  const c = useOutletContext<Campaign>();
  const { pageId } = useParams() as { pageId: string };
  const page = useWikiPage(c.id, pageId);
  const all = useWikiPages(c.id);
  const markersHere = useMarkersLinkingTo(c.id, pageId);
  const nav = useNavigate();
  const isDm = c.my_role !== "player";
  const remove = useAction(() => api.del(`/wiki/${pageId}`), [["wiki", c.id]]);

  if (page.isError) return <div className="p-8">This page doesn't exist or isn't shared with you. <Link className="underline" to={`/c/${c.id}/wiki`}>Back to the wiki</Link></div>;
  if (!page.data) return <div className="p-8 text-ink-500">Loading…</div>;
  const p = page.data;
  const titles = new Map((all.data ?? []).map((x) => [x.id, x.title]));
  const hexRefs = p.refs.filter((r) => r.type === "hex");
  const places = markersHere.data ?? [];

  return (
    <div className="page grid items-start gap-6 space-y-0 lg:grid-cols-[1fr_16rem]">
      <article className="min-w-0 space-y-3">
        <nav aria-label="Breadcrumb" className="text-sm text-ink-500">
          <Link to={`/c/${c.id}/wiki`} className="underline">
            Wiki
          </Link>
          {p.parent_id && titles.get(p.parent_id) && (
            <>
              {" / "}
              <Link to={`/c/${c.id}/wiki/${p.parent_id}`} className="underline">
                {titles.get(p.parent_id)}
              </Link>
            </>
          )}
        </nav>
        <header className="flex flex-wrap items-center gap-2">
          <HexEmblem icon={WIKI_ICONS[p.page_type]} />
          <h1 className="text-4xl leading-tight">{p.title}</h1>
          <TypeBadge t={p.page_type} />
          <VisBadge v={p.visibility} />
          {p.visibility === "known" && p.known_by_names.length > 0 && <span className="text-sm text-ink-500">Known to {p.known_by_names.join(", ")}</span>}
          {p.category && (
            <Link className="text-sm text-ink-500 underline" to={`/c/${c.id}/wiki?category=${encodeURIComponent(p.category)}`}>
              {p.category}
            </Link>
          )}
        </header>
        {p.summary && <p className="prose-fell text-xl text-ink-700 italic">{p.summary}</p>}
        {p.body ? (
          <WikiText text={p.body} cid={c.id} refs={p.refs} isDm={isDm} />
        ) : (
          p.page_type !== "timeline" && <Empty>No text yet.</Empty>
        )}
        {(p.page_type === "timeline" || p.events.length > 0) && <TimelineEvents page={p} cid={c.id} isDm={isDm} />}
        {p.dm_notes !== null && (
          <section className="dm-only" aria-label="DM notes">
            <h2 className="mb-1 text-lg">DM notes, hidden from players</h2>
            {p.dm_notes ? <WikiText text={p.dm_notes} cid={c.id} refs={p.refs} isDm /> : <p className="text-sm text-ink-500 italic">None.</p>}
          </section>
        )}
        {isDm && p.unresolved.length > 0 && (
          <p className="text-sm text-ink-500">
            Wanted pages (linked but not written yet):{" "}
            {p.unresolved.map((t, i) => (
              <span key={t}>
                {i > 0 && ", "}
                <Link className="text-blood-600 underline" to={`/c/${c.id}/wiki/new?title=${encodeURIComponent(t)}&parent=${p.parent_id ?? ""}`}>
                  {t}
                </Link>
              </span>
            ))}
          </p>
        )}
        <p className="text-xs text-ink-500">
          Revision {p.revision} · last edited {fmtDateTime(p.updated_at)}
          {p.updated_by_name && ` by ${p.updated_by_name}`}
        </p>
        {p.can_edit && (
          <div className="flex flex-wrap gap-2">
            <Link className="btn btn-primary" to={`/c/${c.id}/wiki/${p.id}/edit`}>
              Edit
            </Link>
            <Link className="btn" to={`/c/${c.id}/wiki/${p.id}/history`}>
              History
            </Link>
            <SaveAsTemplate cid={c.id} p={p} />
            {p.page_type === "folder" && (
              <Link className="btn" to={`/c/${c.id}/wiki/new?parent=${p.id}`}>
                New page here
              </Link>
            )}
            <button
              className="btn btn-danger ml-auto"
              onClick={() => {
                if (confirm(`Delete “${p.title}” and its history? Pages inside it move to the top level.`))
                  remove.mutate(undefined, { onSuccess: () => nav(`/c/${c.id}/wiki`) });
              }}
            >
              Delete
            </button>
          </div>
        )}
        <ErrorText error={remove.error} />
      </article>

      <aside className="space-y-3">
        {Object.keys(p.attributes).length > 0 && (
          <dl className="card grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            {Object.entries(p.attributes).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="font-semibold">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        )}
        {(hexRefs.length > 0 || places.length > 0) && (
          <SideList title="On the map">
            {places.map((m) => (
              <li key={m.id}>
                <Link
                  className="underline"
                  to={`/c/${c.id}/map?map=${m.map_id}&${m.map_kind === "image" ? `pin=${m.id}` : `at=${m.q},${m.r}`}`}
                  title={`Show on ${m.map_name}`}
                >
                  {m.label}
                </Link>{" "}
                <span className="text-xs text-ink-500">({m.map_name})</span>
              </li>
            ))}
            {hexRefs.map((h) => (
              <li key={h.id}>
                <Link className="underline" to={`/c/${c.id}/journal?hex=${h.id}`} title="Chronicle entries for this hex">
                  {h.name}
                </Link>
              </li>
            ))}
          </SideList>
        )}
        {p.children.length > 0 && (
          <SideList title="Pages inside">
            {p.children.map((x) => (
              <li key={x.id}>
                <Link className="underline" to={`/c/${c.id}/wiki/${x.id}`}>
                  {x.title}
                </Link>
              </li>
            ))}
          </SideList>
        )}
        <SideList title="Linked from">
          {p.backlinks.length === 0 && <li className="text-ink-500 italic">No other pages link here.</li>}
          {p.backlinks.map((x) => (
            <li key={x.id}>
              <Link className="underline" to={`/c/${c.id}/wiki/${x.id}`}>
                {x.title}
              </Link>
            </li>
          ))}
        </SideList>
      </aside>
    </div>
  );
}

function TimelineEvents({ page, cid, isDm }: { page: WikiPage; cid: string; isDm: boolean }) {
  if (page.events.length === 0) return <Empty>No events yet.{page.can_edit ? " Edit the page to add some." : ""}</Empty>;
  return (
    <ol className="relative ml-2 space-y-4 border-l-2 border-ink-700/30 pl-5" aria-label="Timeline">
      {page.events.map((e) => (
        <li key={e.id} className="relative">
          <span
            aria-hidden
            className={`absolute top-1.5 -left-[1.72rem] h-3 w-3 rounded-full border-2 border-ink-700 ${e.dm_only ? "bg-ink-900" : "bg-parchment-50"}`}
          />
          {(e.day_label || e.date) && <p className="text-sm font-semibold tracking-wide text-moss-700 uppercase">{e.day_label || e.date}</p>}
          <h3 className="flex flex-wrap items-center gap-2 text-lg font-bold">
            {e.title}
            {e.dm_only && <span className="badge badge-secret">DM only</span>}
          </h3>
          {e.text && <WikiText text={e.text} cid={cid} refs={page.refs} isDm={isDm} />}
        </li>
      ))}
    </ol>
  );
}

function SideList({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="card text-sm">
      <h2 className="mb-1 font-semibold">{title}</h2>
      <ul className="space-y-0.5">{children}</ul>
    </section>
  );
}

// ------------------------------------------------------------------ editor

function EventsEditor({ events, onChange, cid }: { events: EventDraft[]; onChange: (v: EventDraft[]) => void; cid: string }) {
  const cal = useWorldCalendar(cid).data;
  const sortByDay = () =>
    onChange([...events].sort((a, b) => (a.day ?? Number.MAX_SAFE_INTEGER) - (b.day ?? Number.MAX_SAFE_INTEGER)));
  const put = (i: number, patch: Partial<EventDraft>) => onChange(events.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  const move = (i: number, by: number) => {
    const next = [...events];
    const [e] = next.splice(i, 1);
    next.splice(i + by, 0, e);
    onChange(next);
  };
  const insert = (at: number) => onChange([...events.slice(0, at), eventDraft(), ...events.slice(at)]);
  return (
    <fieldset className="space-y-2 text-sm">
      <legend className="font-semibold">Timeline events</legend>
      <p className="text-xs text-ink-500">
        Events show in this order. Dates are free text in your world's calendar, such as “Spring, 1203 DR” or “Year of the
        Wolf”. Event text takes the same <code>[[links]]</code> as the page text. DM-only events are never shown to players.
      </p>
      {cal?.configured && events.some((e) => e.day !== null) && (
        <button type="button" className="btn text-xs" onClick={sortByDay}>
          Sort by calendar date
        </button>
      )}
      {events.length === 0 && <p className="text-ink-500 italic">No events yet.</p>}
      <ol className="space-y-2">
        {events.map((e, i) => (
          <li key={e.key} className={`card space-y-1 ${e.dm_only ? "border-2 border-dashed border-ink-900/40" : ""}`}>
            <div className="grid gap-2 sm:grid-cols-[12rem_1fr]">
              <input className="input" aria-label="Date" placeholder="Date, e.g. Spring 1203" maxLength={80} value={e.date} onChange={(x) => put(i, { date: x.target.value })} />
              <input className="input" aria-label="Event title" placeholder="What happened" maxLength={160} value={e.title} onChange={(x) => put(i, { title: x.target.value })} />
            </div>
            {cal?.configured && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {e.day === null ? (
                  <button type="button" className="btn text-xs" onClick={() => put(i, { day: cal.today_day ?? 0 })}>
                    Pick a calendar date
                  </button>
                ) : (
                  <>
                    <span>Calendar date</span>
                    <WorldDatePicker cal={cal} value={e.day} onChange={(day) => put(i, { day })} />
                    <span className="text-ink-500">{dayLabel(cal, e.day)}</span>
                    <button type="button" className="underline" onClick={() => put(i, { day: null })}>
                      clear
                    </button>
                  </>
                )}
              </div>
            )}
            <textarea className="input min-h-16 font-serif" aria-label="Event text" maxLength={5000} value={e.text} onChange={(x) => put(i, { text: x.target.value })} />
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={e.dm_only} onChange={(x) => put(i, { dm_only: x.target.checked })} /> DM only
              </label>
              <span className="ml-auto flex gap-1">
                <button type="button" className="btn px-2" aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)}>
                  ↑
                </button>
                <button type="button" className="btn px-2" aria-label="Move down" disabled={i === events.length - 1} onClick={() => move(i, 1)}>
                  ↓
                </button>
                <button type="button" className="btn" onClick={() => insert(i + 1)}>
                  Add below
                </button>
                <button type="button" className="btn" aria-label="Remove event" onClick={() => onChange(events.filter((_, j) => j !== i))}>
                  ✕
                </button>
              </span>
            </div>
          </li>
        ))}
      </ol>
      <button type="button" className="btn" onClick={() => insert(events.length)}>
        Add an event
      </button>
    </fieldset>
  );
}

function HexPicker({ cid, value, onChange }: { cid: string; value: string[]; onChange: (v: string[]) => void }) {
  const maps = useMaps(cid);
  const [mapId, setMapId] = useState<string>();
  const current = mapId ?? maps.data?.[0]?.id;
  const view = useMapView(current, false);
  const cells = useMemo(
    () =>
      (view.data?.cells ?? [])
        .filter((x) => !value.includes(x.id))
        .sort((a, b) => (b.label ? 1 : 0) - (a.label ? 1 : 0) || a.label.localeCompare(b.label) || a.r - b.r || a.q - b.q),
    [view.data, value],
  );
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {(maps.data?.length ?? 0) > 1 && (
        <select className="input w-auto" aria-label="Map" value={current} onChange={(e) => setMapId(e.target.value)}>
          {maps.data!.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      )}
      <select
        className="input w-auto"
        aria-label="Add a hex"
        value=""
        onChange={(e) => e.target.value && onChange([...value, e.target.value])}
      >
        <option value="">Link a hex…</option>
        {cells.map((x) => (
          <option key={x.id} value={x.id}>
            {x.label || "Unnamed"} ({x.q},{x.r}){x.visibility !== "revealed" ? " · hidden" : ""}
          </option>
        ))}
      </select>
    </div>
  );
}

type Draft = {
  title: string;
  page_type: WikiPageType;
  category: string;
  visibility: WikiVisibility;
  parent_id: string;
  summary: string;
  attributes: [string, string][];
  body: string;
  dm_notes: string;
  hex_ids: string[];
  events: EventDraft[];
  known_by: string[];
  note: string;
};

type EventDraft = { key: string; id?: string; date: string; day: number | null; title: string; text: string; dm_only: boolean };

let eventKey = 0;
const eventDraft = (e?: WikiEvent): EventDraft => ({
  key: `e${++eventKey}`,
  id: e?.id,
  date: e?.date ?? "",
  day: e?.day ?? null,
  title: e?.title ?? "",
  text: e?.edit_text ?? "",
  dm_only: e?.dm_only ?? false,
});

function draftFrom(p: WikiPage | undefined, params: URLSearchParams): Draft {
  return {
    title: p?.title ?? params.get("title") ?? "",
    page_type: p?.page_type ?? ((params.get("type") as WikiPageType) || "lore"),
    category: p?.category ?? "",
    visibility: p?.visibility ?? "draft",
    parent_id: p?.parent_id ?? params.get("parent") ?? "",
    summary: p?.summary ?? "",
    attributes: Object.entries(p?.attributes ?? {}),
    body: p?.edit_body ?? "",
    dm_notes: p?.edit_dm_notes ?? "",
    hex_ids: p?.hex_ids ?? [],
    events: (p?.events ?? []).map(eventDraft),
    known_by: p?.known_by ?? [],
    note: "",
  };
}

export function WikiEdit() {
  const c = useOutletContext<Campaign>();
  const { pageId } = useParams() as { pageId?: string };
  const page = useWikiPage(c.id, pageId);
  if (pageId && !page.data) return <div className="p-8 text-ink-500">{page.isError ? "Page not found." : "Loading…"}</div>;
  return <Editor key={pageId ?? "new"} c={c} page={page.data} />;
}

function Editor({ c, page }: { c: Campaign; page?: WikiPage }) {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const [d, setD] = useState<Draft>(() => draftFrom(page, params));
  const all = useWikiPages(c.id);
  const categories = useWikiCategories(c.id);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const applyTemplate = (t: WikiTemplate) =>
    setD((x) => ({
      ...x,
      page_type: t.page_type,
      category: t.category || x.category,
      summary: t.summary || x.summary,
      attributes: Object.entries(t.attributes),
      body: t.body,
      dm_notes: t.dm_notes,
    }));
  // Arriving from a template's link (?template=<id>): fill the form once it has loaded.
  const fromLink = params.get("template");
  const templates = useWikiTemplates(c.id, !page && !!fromLink);
  const applied = useRef(false);
  useEffect(() => {
    const t = templates.data?.find((x) => x.id === fromLink);
    if (t && !applied.current) {
      applied.current = true;
      applyTemplate(t);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [templates.data, fromLink]);
  const hexNames = new Map((page?.refs ?? []).filter((r) => r.type === "hex").map((r) => [r.id, r.name]));

  const save = useAction(
    () => {
      const payload = {
        title: d.title,
        page_type: d.page_type,
        category: d.category.trim(),
        visibility: d.visibility,
        parent_id: d.parent_id || null,
        summary: d.summary,
        attributes: Object.fromEntries(d.attributes.filter(([k]) => k.trim())),
        body: d.body,
        dm_notes: d.dm_notes,
        hex_ids: d.hex_ids,
        events: d.events
          .filter((e) => e.title.trim())
          .map((e) => ({ id: e.id, date: e.date, day: e.day, title: e.title, text: e.text, dm_only: e.dm_only })),
        known_by: d.known_by,
      };
      return page
        ? api.patch<WikiPage>(`/wiki/${page.id}`, { ...payload, base_revision: page.revision, note: d.note })
        : api.post<WikiPage>(`/campaigns/${c.id}/wiki`, payload);
    },
    [["wiki", c.id]],
  );

  return (
    <form
      className="page"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(undefined, { onSuccess: (p) => nav(`/c/${c.id}/wiki/${p.id}`) });
      }}
    >
      <h1 className="text-3xl">{page ? `Edit “${page.title}”` : "New wiki page"}</h1>
      {!page && <TemplatePicker cid={c.id} onPick={applyTemplate} />}
      <div className="grid gap-2 sm:grid-cols-[1fr_10rem_12rem]">
        <label className="text-sm">
          Title
          <input className="input" required maxLength={160} value={d.title} onChange={(e) => set("title", e.target.value)} />
        </label>
        <label className="text-sm">
          Type
          <select className="input" value={d.page_type} onChange={(e) => set("page_type", e.target.value as WikiPageType)}>
            {PAGE_TYPES.map(([t, l]) => (
              <option key={t} value={t}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          Category
          <input className="input" list="wiki-categories" maxLength={60} value={d.category} onChange={(e) => set("category", e.target.value)} />
          <datalist id="wiki-categories">
            {categories.data?.map((x) => <option key={x} value={x} />)}
          </datalist>
        </label>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="text-sm">
          Inside folder or page
          <select className="input" value={d.parent_id} onChange={(e) => set("parent_id", e.target.value)}>
            <option value="">Top level</option>
            {(all.data ?? [])
              .filter((x) => x.id !== page?.id)
              .sort((a, b) => (a.page_type === "folder" ? 0 : 1) - (b.page_type === "folder" ? 0 : 1) || a.title.localeCompare(b.title))
              .map((x) => (
                <option key={x.id} value={x.id}>
                  {x.page_type === "folder" ? "Folder: " : ""}
                  {x.title}
                </option>
              ))}
          </select>
        </label>
        <fieldset className="text-sm">
          <legend>Who can see it</legend>
          <div className="flex flex-wrap gap-3 pt-1">
            {VIS.map(([v, label, help]) => (
              <label key={v} className="flex items-center gap-1" title={help}>
                <input type="radio" name="visibility" checked={d.visibility === v} onChange={() => set("visibility", v)} /> {label}
              </label>
            ))}
          </div>
          <p className="text-xs text-ink-500">{VIS.find(([v]) => v === d.visibility)![2]}</p>
          {d.visibility === "known" && <KnownByPicker cid={c.id} value={d.known_by} onChange={(ids) => set("known_by", ids)} />}
        </fieldset>
      </div>
      <label className="block text-sm">
        One-line summary
        <input className="input" maxLength={500} value={d.summary} onChange={(e) => set("summary", e.target.value)} />
      </label>

      <fieldset className="space-y-1 text-sm">
        <legend>Facts box</legend>
        {d.attributes.map(([k, v], i) => (
          <div key={i} className="flex gap-2">
            <input
              className="input w-40"
              aria-label="Fact name"
              placeholder="e.g. Race"
              value={k}
              onChange={(e) => set("attributes", d.attributes.map((a, j) => (j === i ? [e.target.value, a[1]] : a)))}
            />
            <input
              className="input"
              aria-label="Fact value"
              value={v}
              onChange={(e) => set("attributes", d.attributes.map((a, j) => (j === i ? [a[0], e.target.value] : a)))}
            />
            <button type="button" className="btn" aria-label="Remove fact" onClick={() => set("attributes", d.attributes.filter((_, j) => j !== i))}>
              ✕
            </button>
          </div>
        ))}
        <button type="button" className="btn" onClick={() => set("attributes", [...d.attributes, ["", ""]])}>
          Add a fact
        </button>
      </fieldset>

      <label className="block text-sm">
        Text
        <textarea className="input min-h-72 font-serif" value={d.body} onChange={(e) => set("body", e.target.value)} />
      </label>
      <p className="text-xs text-ink-500">
        Link pages with <code>[[Page title]]</code> or <code>[[Page title|shown text]]</code>, characters with{" "}
        <code>[[@Character name]]</code>. Links keep working when things are renamed. A link to a page that doesn't exist yet
        shows in red for DMs. Also: <code># Heading</code>, <code>- list</code>, <code>**bold**</code>, <code>*italic*</code>,{" "}
        <code>[text](https://…)</code>.
      </p>
      {(d.page_type === "timeline" || d.events.length > 0) && (
        <EventsEditor events={d.events} onChange={(v) => set("events", v)} cid={c.id} />
      )}
      <label className="block text-sm">
        DM notes (never shown to players)
        <textarea className="input min-h-24 font-serif" value={d.dm_notes} onChange={(e) => set("dm_notes", e.target.value)} />
      </label>

      <fieldset className="space-y-1 text-sm">
        <legend>Map hexes</legend>
        <ul className="flex flex-wrap gap-1">
          {d.hex_ids.map((h) => (
            <li key={h} className="badge badge-plain">
              {hexNames.get(h) ?? "Hex"}{" "}
              <button type="button" aria-label="Unlink hex" onClick={() => set("hex_ids", d.hex_ids.filter((x) => x !== h))}>
                ✕
              </button>
            </li>
          ))}
        </ul>
        <HexPicker cid={c.id} value={d.hex_ids} onChange={(v) => set("hex_ids", v)} />
      </fieldset>

      {page && (
        <label className="block text-sm">
          What changed (optional, shown in history)
          <input className="input" maxLength={200} value={d.note} onChange={(e) => set("note", e.target.value)} />
        </label>
      )}
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!d.title.trim() || save.isPending}>
          {page ? "Save" : "Create page"}
        </button>
        <button type="button" className="btn" onClick={() => nav(-1)}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
    </form>
  );
}

// ------------------------------------------------------------------ history

function Diff({ lines }: { lines: DiffLine[] }) {
  if (lines.every((l) => l.op === "same")) return <p className="text-sm text-ink-500 italic">No change.</p>;
  return (
    <pre className="overflow-x-auto rounded border border-ink-700/10 bg-parchment-50 p-2 text-sm whitespace-pre-wrap">
      {lines.map((l, i) => (
        <div
          key={i}
          className={l.op === "add" ? "bg-moss-600/15" : l.op === "del" ? "bg-blood-600/15 line-through decoration-blood-600/40" : "text-ink-500"}
        >
          <span aria-hidden className="select-none">{l.op === "add" ? "+ " : l.op === "del" ? "− " : "  "}</span>
          <span className="sr-only">{l.op === "add" ? "added: " : l.op === "del" ? "removed: " : ""}</span>
          {l.text || " "}
        </div>
      ))}
    </pre>
  );
}

function flat(r: WikiRevision): [string, string][] {
  const s = r.snapshot;
  return [
    ["Title", s.title],
    ["Type", TYPE_LABEL[s.page_type] ?? s.page_type],
    ["Visibility", VIS.find(([v]) => v === s.visibility)?.[1] ?? s.visibility],
    ["Category", s.category],
    ["Summary", s.summary],
    ["Facts", Object.entries(s.attributes ?? {}).map(([k, v]) => `${k}: ${v}`).join("\n")],
    ["Text", s.body],
    ["DM notes", s.dm_notes],
    [
      "Events",
      (s.events ?? []).map((e) => `${e.date ? `${e.date}: ` : ""}${e.title}${e.dm_only ? " (DM only)" : ""}${e.text ? `\n  ${e.text}` : ""}`).join("\n"),
    ],
    ["Hexes", `${s.hex_ids?.length ?? 0} linked`],
  ];
}

export function WikiHistory() {
  const c = useOutletContext<Campaign>();
  const { pageId } = useParams() as { pageId: string };
  const page = useWikiPage(c.id, pageId);
  const revs = useWikiRevisions(c.id, pageId, c.my_role !== "player");
  const [sel, setSel] = useState<[number?, number?]>([]);
  const newest = revs.data?.[0]?.number;
  const a = sel[0] ?? (newest !== undefined && newest > 1 ? newest - 1 : undefined);
  const b = sel[1] ?? newest;
  const ra = useWikiRevision(c.id, pageId, a);
  const rb = useWikiRevision(c.id, pageId, b);
  const nav = useNavigate();
  const restore = useAction((n: number) => api.post(`/wiki/${pageId}/revisions/${n}/restore`), [["wiki", c.id]]);

  if (c.my_role === "player") return <div className="p-8">Page history is for DMs.</div>;
  return (
    <div className="page">
      <nav className="text-sm text-ink-500">
        <Link to={`/c/${c.id}/wiki`} className="underline">
          Wiki
        </Link>{" "}
        /{" "}
        <Link to={`/c/${c.id}/wiki/${pageId}`} className="underline">
          {page.data?.title ?? "Page"}
        </Link>
      </nav>
      <h1 className="text-3xl">History</h1>
      <ErrorText error={revs.error ?? restore.error} />
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left">
            <th className="w-12">From</th>
            <th className="w-12">To</th>
            <th>Revision</th>
            <th className="hidden sm:table-cell">Note</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {revs.data?.map((r) => (
            <tr key={r.number} className="border-t border-ink-700/10">
              <td>
                <input type="radio" name="from" aria-label={`Compare from revision ${r.number}`} checked={a === r.number} onChange={() => setSel([r.number, b])} />
              </td>
              <td>
                <input type="radio" name="to" aria-label={`Compare to revision ${r.number}`} checked={b === r.number} onChange={() => setSel([a, r.number])} />
              </td>
              <td className="py-1">
                <span className="font-medium">#{r.number}</span> · {fmtDateTime(r.created_at)}
                {r.author_name && ` · ${r.author_name}`}
              </td>
              <td className="hidden text-ink-500 sm:table-cell">{r.note}</td>
              <td className="text-right">
                {r.number !== newest && (
                  <button
                    className="btn"
                    disabled={restore.isPending}
                    onClick={() => {
                      if (confirm(`Restore revision ${r.number}? This saves it as a new revision; nothing is lost.`))
                        restore.mutate(r.number, { onSuccess: () => nav(`/c/${c.id}/wiki/${pageId}`) });
                    }}
                  >
                    Restore
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {ra.data && rb.data && (
        <section className="space-y-3">
          <h2 className="text-xl">
            Changes from #{ra.data.number} to #{rb.data.number}
          </h2>
          {flat(ra.data).map(([label, before], i) => {
            const after = flat(rb.data!)[i][1];
            if (before === after) return null;
            return (
              <div key={label}>
                <h3 className="text-sm font-semibold">{label}</h3>
                <Diff lines={diffLines(before, after)} />
              </div>
            );
          })}
          {flat(ra.data).every(([, v], i) => v === flat(rb.data!)[i][1]) && <Empty>These revisions are the same.</Empty>}
        </section>
      )}
      {revs.data?.length === 1 && <Empty>Only one revision so far.</Empty>}
    </div>
  );
}

// ------------------------------------------------------------------ connections graph

const NODE_FILL: Record<WikiPageType, string> = {
  npc: "fill-blood-600",
  place: "fill-moss-600",
  faction: "fill-ink-700",
  item: "fill-warn-text",
  lore: "fill-parchment-300",
  folder: "fill-parchment-200",
  timeline: "fill-moss-700",
};

export function WikiGraph() {
  const c = useOutletContext<Campaign>();
  const g = useWikiGraph(c.id);
  const nav = useNavigate();
  const [focus, setFocus] = useState<string | null>(null);
  const [showLonely, setShowLonely] = useState(false);
  const W = 960;
  const H = 640;
  const data = useMemo(() => {
    if (!g.data) return null;
    const linked = new Set(g.data.edges.flat());
    const nodes = g.data.nodes.filter((n) => n.page_type !== "folder" && (showLonely || linked.has(n.id)));
    const index = new Map(nodes.map((n, i) => [n.id, i]));
    const edges = g.data.edges
      .filter(([a, b]) => index.has(a) && index.has(b))
      .map(([a, b]) => [index.get(a)!, index.get(b)!] as [number, number]);
    return { nodes, edges, pts: forceLayout(nodes.length, edges, { width: W, height: H }), lonely: g.data.nodes.length - linked.size };
  }, [g.data, showLonely]);

  const near = new Set<number>();
  if (data && focus) {
    const i = data.nodes.findIndex((n) => n.id === focus);
    near.add(i);
    for (const [a, b] of data.edges) {
      if (a === i) near.add(b);
      if (b === i) near.add(a);
    }
  }
  const dim = (i: number) => focus !== null && !near.has(i);

  return (
    <div className="page">
      <nav className="text-sm text-ink-500">
        <Link to={`/c/${c.id}/wiki`} className="underline">
          Wiki
        </Link>
      </nav>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-bold">Connections</h1>
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={showLonely} onChange={(e) => setShowLonely(e.target.checked)} /> Show pages with no links
        </label>
      </div>
      <p className="text-sm text-ink-500">
        Each line is a link between two pages. Hover a page to see what it's connected to; click to open it.
      </p>
      <ErrorText error={g.error} />
      {data && data.nodes.length === 0 && <Empty>No pages link to each other yet.</Empty>}
      {data && data.nodes.length > 0 && (
        <div className="card overflow-x-auto p-0">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full min-w-[640px]" role="img" aria-label="Graph of links between wiki pages">
            {data.edges.map(([a, b], i) => (
              <line
                key={i}
                x1={data.pts[a].x}
                y1={data.pts[a].y}
                x2={data.pts[b].x}
                y2={data.pts[b].y}
                className={`stroke-ink-500 ${dim(a) || dim(b) ? "opacity-10" : "opacity-50"}`}
                strokeWidth={1.5}
              />
            ))}
            {data.nodes.map((n, i) => (
              <g
                key={n.id}
                transform={`translate(${data.pts[i].x},${data.pts[i].y})`}
                className={`cursor-pointer ${dim(i) ? "opacity-25" : ""}`}
                tabIndex={0}
                role="link"
                aria-label={`${n.title} (${TYPE_LABEL[n.page_type]})`}
                onMouseEnter={() => setFocus(n.id)}
                onMouseLeave={() => setFocus(null)}
                onFocus={() => setFocus(n.id)}
                onBlur={() => setFocus(null)}
                onClick={() => nav(`/c/${c.id}/wiki/${n.id}`)}
                onKeyDown={(e) => e.key === "Enter" && nav(`/c/${c.id}/wiki/${n.id}`)}
              >
                <circle r={9} className={`${NODE_FILL[n.page_type]} stroke-ink-900`} strokeWidth={1} />
                <text y={-14} textAnchor="middle" className="fill-ink-900 text-[12px] font-medium" paintOrder="stroke" stroke="var(--color-parchment-50)" strokeWidth={3}>
                  {n.title}
                </text>
              </g>
            ))}
          </svg>
        </div>
      )}
      <ul className="flex flex-wrap gap-3 text-xs" aria-label="Legend">
        {PAGE_TYPES.filter(([t]) => t !== "folder").map(([t, label]) => (
          <li key={t} className="flex items-center gap-1">
            <svg width="12" height="12" aria-hidden>
              <circle cx="6" cy="6" r="5" className={`${NODE_FILL[t]} stroke-ink-900`} strokeWidth={1} />
            </svg>
            {label}
          </li>
        ))}
      </ul>
    </div>
  );
}
