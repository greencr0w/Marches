import { useMemo, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import HexMap from "../components/HexMap";
import { ErrorText } from "../components/ui";
import { api } from "../lib/api";
import { type Axial, axialToOffset, key } from "../lib/hex";
import { useAction, useJournal, useMapView, useMaps, useTiles } from "../lib/queries";
import type { Campaign, Cell, MapView, Marker, Tile, Visibility } from "../lib/types";

type Mode = "paint" | "select";
const VIS_LABEL: Record<Visibility, string> = { unknown: "Fogged", revealed: "Revealed", dm_only: "DM only" };
const ERASER = "__erase__";

export default function MapPage() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const maps = useMaps(c.id);
  const mapId = maps.data?.[0]?.id;
  const [preview, setPreview] = useState(false);
  const view = useMapView(mapId, preview);
  const tiles = useTiles(c.id);
  const tileMap = useMemo(() => new Map((tiles.data ?? []).map((t) => [t.id, t])), [tiles.data]);

  const [mode, setMode] = useState<Mode>(isDm ? "paint" : "select");
  const [tileId, setTileId] = useState<string | null>(null);
  const [rotation, setRotation] = useState(0);
  const [paintVis, setPaintVis] = useState<Visibility>("unknown");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [showCoords, setShowCoords] = useState(false);

  const inv = [["map", mapId]];
  const paint = useAction(({ q, r }: Axial) => {
    if (tileId === ERASER) return api.del(`/maps/${mapId}/cells/${q}/${r}`).catch(() => undefined);
    const existing = view.data?.cells.find((x) => x.q === q && x.r === r);
    return api.put(`/maps/${mapId}/cells/${q}/${r}`, {
      tile_id: tileId,
      rotation,
      visibility: existing?.visibility ?? paintVis,
      label: existing?.label ?? "",
      dm_notes: existing?.dm_notes ?? "",
    });
  }, inv);
  const reveal = useAction(
    (reveal: boolean) =>
      api.post(`/maps/${mapId}/reveal`, {
        cells: [...selected].map((k) => {
          const [q, r] = k.split(",").map(Number);
          return { q, r };
        }),
        reveal,
      }),
    inv,
  );

  const dmView = !!view.data?.is_dm_view;
  const onHexClick = (a: Axial, { shift }: { shift: boolean }) => {
    const k = key(a.q, a.r);
    if (dmView && mode === "paint" && tileId) {
      paint.mutate(a);
      return;
    }
    setSelected((s) => {
      if (shift) {
        const n = new Set(s);
        if (n.has(k)) n.delete(k);
        else n.add(k);
        return n;
      }
      return s.size === 1 && s.has(k) ? new Set() : new Set([k]);
    });
  };

  if (!view.data || !tiles.data) return <div className="p-8 text-ink-500">Loading map…</div>;
  const v = view.data;
  const single = selected.size === 1 ? [...selected][0] : null;
  const selCell = single ? v.cells.find((x) => key(x.q, x.r) === single) : undefined;
  const selAxial = single ? (([q, r]) => ({ q, r }))(single.split(",").map(Number)) : undefined;

  return (
    <div className="flex h-full flex-col md:flex-row">
      <div className="relative min-h-[55vh] flex-1 md:min-h-0">
        <HexMap
          map={v.map}
          cells={v.cells}
          markers={v.markers}
          tiles={tileMap}
          dmView={dmView}
          selected={selected}
          showCoords={showCoords}
          onHexClick={onHexClick}
        />
        <div className="absolute top-2 left-2 flex gap-2 text-xs">
          <label className="flex items-center gap-1 rounded bg-parchment-50/90 px-2 py-1 shadow">
            <input type="checkbox" checked={showCoords} onChange={(e) => setShowCoords(e.target.checked)} /> Coordinates
          </label>
          {isDm && (
            <label className="flex items-center gap-1 rounded bg-parchment-50/90 px-2 py-1 shadow">
              <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> See what players see
            </label>
          )}
        </div>
        {v.cells.length === 0 && !dmView && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <p className="rounded bg-parchment-50/90 px-4 py-2 font-display text-lg italic shadow">
              The map is blank. Go and explore.
            </p>
          </div>
        )}
      </div>

      <aside className="w-full space-y-3 overflow-y-auto border-t border-ink-700/20 bg-parchment-50 p-3 md:w-80 md:border-t-0 md:border-l">
        <h2 className="text-lg font-semibold">{v.map.name}</h2>
        {dmView && (
          <>
            <div className="flex gap-1">
              {(["paint", "select"] as Mode[]).map((m) => (
                <button
                  key={m}
                  className={`btn flex-1 justify-center ${mode === m ? "bg-ink-700 text-parchment-50 hover:bg-ink-700" : ""}`}
                  onClick={() => setMode(m)}
                >
                  {m === "paint" ? "Place tiles" : "Select & reveal"}
                </button>
              ))}
            </div>
            {mode === "paint" ? (
              <PaintPanel
                tiles={tiles.data}
                tileId={tileId}
                setTileId={setTileId}
                rotation={rotation}
                setRotation={setRotation}
                paintVis={paintVis}
                setPaintVis={setPaintVis}
                cid={c.id}
              />
            ) : (
              <div className="space-y-2 text-sm">
                <p className="text-ink-500">Click hexes to select; shift-click to select several.</p>
                <div className="flex gap-2">
                  <button className="btn btn-primary" disabled={!selected.size} onClick={() => reveal.mutate(true)}>
                    Reveal {selected.size || ""}
                  </button>
                  <button className="btn" disabled={!selected.size} onClick={() => reveal.mutate(false)}>
                    Fog
                  </button>
                  <button className="btn" disabled={!selected.size} onClick={() => setSelected(new Set())}>
                    Clear
                  </button>
                </div>
                <p className="text-xs text-ink-500">DM-only hexes are never revealed in bulk.</p>
              </div>
            )}
            <ErrorText error={paint.error ?? reveal.error} />
          </>
        )}

        {selAxial && (
          <HexInspector
            key={single}
            cid={c.id}
            view={v}
            at={selAxial}
            cell={selCell}
            markers={v.markers.filter((m) => m.q === selAxial.q && m.r === selAxial.r)}
            tile={selCell?.tile_id ? tileMap.get(selCell.tile_id) : undefined}
          />
        )}
        {!selAxial && !dmView && <p className="text-sm text-ink-500">Tap a hex to see what is known about it.</p>}
      </aside>
    </div>
  );
}

function PaintPanel(props: {
  tiles: Tile[];
  tileId: string | null;
  setTileId: (s: string | null) => void;
  rotation: number;
  setRotation: (n: number) => void;
  paintVis: Visibility;
  setPaintVis: (v: Visibility) => void;
  cid: string;
}) {
  const groups = useMemo(() => {
    const g = new Map<string, Tile[]>();
    for (const t of props.tiles) g.set(t.category, [...(g.get(t.category) ?? []), t]);
    return [...g.entries()];
  }, [props.tiles]);

  return (
    <div className="space-y-3 text-sm">
      <div>
        <div className="mb-1 text-xs font-semibold text-ink-500 uppercase">New tiles start</div>
        <select className="input" value={props.paintVis} onChange={(e) => props.setPaintVis(e.target.value as Visibility)}>
          {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
            <option key={k} value={k}>
              {VIS_LABEL[k]}
            </option>
          ))}
        </select>
      </div>
      <div className="flex items-center gap-2">
        <span className="text-xs font-semibold text-ink-500 uppercase">Rotation</span>
        <button className="btn px-2" onClick={() => props.setRotation((props.rotation + 5) % 6)} aria-label="Rotate left">
          ⟲
        </button>
        <span className="w-8 text-center">{props.rotation * 60}°</span>
        <button className="btn px-2" onClick={() => props.setRotation((props.rotation + 1) % 6)} aria-label="Rotate right">
          ⟳
        </button>
      </div>
      <button
        className={`btn w-full justify-center ${props.tileId === ERASER ? "ring-2 ring-blood-600" : ""}`}
        onClick={() => props.setTileId(props.tileId === ERASER ? null : ERASER)}
      >
        Eraser (remove tile)
      </button>
      {groups.map(([cat, ts]) => (
        <div key={cat}>
          <div className="mb-1 text-xs font-semibold text-ink-500 uppercase">{cat}</div>
          <div className="grid grid-cols-4 gap-1">
            {ts.map((t) => (
              <button
                key={t.id}
                title={t.name}
                onClick={() => props.setTileId(props.tileId === t.id ? null : t.id)}
                className={`flex aspect-square flex-col items-center justify-center rounded border text-[10px] leading-tight ${
                  props.tileId === t.id ? "border-blood-600 ring-2 ring-blood-600" : "border-ink-700/20"
                }`}
                style={{ background: t.color, color: isDark(t.color) ? "#fbf7ee" : "#2b2219" }}
              >
                {t.image_id ? (
                  <img src={`/api/media/${t.image_id}`} alt="" className="h-6 w-6 object-cover" />
                ) : (
                  <span className="text-base">{t.glyph}</span>
                )}
                <span className="truncate px-0.5">{t.name}</span>
              </button>
            ))}
          </div>
        </div>
      ))}
      <CustomTileForm cid={props.cid} />
      {!props.tileId && <p className="text-xs text-ink-500">Pick a tile, then click hexes to place it.</p>}
    </div>
  );
}

function isDark(hex: string) {
  const n = parseInt(hex.slice(1, 7), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  return 0.299 * r + 0.587 * g + 0.114 * b < 120;
}

function CustomTileForm({ cid }: { cid: string }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("Custom");
  const [color, setColor] = useState("#a0a0a0");
  const [file, setFile] = useState<File | null>(null);
  const create = useAction(async () => {
    const image = file ? await api.upload<{ id: string }>(`/campaigns/${cid}/media/tiles`, file) : null;
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "tile";
    return api.post(`/campaigns/${cid}/tiles`, {
      key: `${slug}-${Date.now().toString(36)}`,
      name,
      category,
      color,
      image_id: image?.id ?? null,
    });
  }, [["tiles", cid]]);

  if (!open)
    return (
      <button className="btn w-full justify-center" onClick={() => setOpen(true)}>
        + Add custom tile
      </button>
    );
  return (
    <div className="space-y-2 rounded border border-ink-700/20 p-2">
      <input className="input" placeholder="Tile name" value={name} onChange={(e) => setName(e.target.value)} />
      <div className="flex gap-2">
        <input className="input" placeholder="Category" value={category} onChange={(e) => setCategory(e.target.value)} />
        <input type="color" value={color} onChange={(e) => setColor(e.target.value)} className="h-8 w-10" />
      </div>
      <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <div className="flex gap-2">
        <button
          className="btn btn-primary"
          disabled={!name.trim() || create.isPending}
          onClick={() => create.mutate(undefined, { onSuccess: () => setOpen(false) })}
        >
          Add tile
        </button>
        <button className="btn" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      <ErrorText error={create.error} />
    </div>
  );
}

function HexInspector(props: { cid: string; view: MapView; at: Axial; cell?: Cell; markers: Marker[]; tile?: Tile }) {
  const { cid, view, at, cell, markers, tile } = props;
  const dm = view.is_dm_view;
  const mapId = view.map.id;
  const [col, row] = axialToOffset(at, view.map.orientation);
  const [label, setLabel] = useState(cell?.label ?? "");
  const [notes, setNotes] = useState(cell?.dm_notes ?? "");
  const [vis, setVis] = useState<Visibility>(cell?.visibility ?? "unknown");
  const [mLabel, setMLabel] = useState("");
  const [mKind, setMKind] = useState<Marker["kind"]>("poi");
  const [mVis, setMVis] = useState<Visibility>("unknown");
  const entries = useJournal(cid, { hex_id: cell?.id }, !!cell);
  const inv = [["map", mapId]];

  const save = useAction(
    () =>
      api.put(`/maps/${mapId}/cells/${at.q}/${at.r}`, {
        tile_id: cell?.tile_id ?? null,
        rotation: cell?.rotation ?? 0,
        visibility: vis,
        label,
        dm_notes: notes,
      }),
    inv,
  );
  const addMarker = useAction(
    () => api.post(`/maps/${mapId}/markers`, { q: at.q, r: at.r, kind: mKind, label: mLabel, visibility: mVis }),
    inv,
  );
  const setMarkerVis = useAction(
    ({ id, visibility }: { id: string; visibility: Visibility }) => api.patch(`/markers/${id}`, { visibility }),
    inv,
  );
  const delMarker = useAction((id: string) => api.del(`/markers/${id}`), inv);

  return (
    <section className="space-y-2 border-t border-ink-700/20 pt-3 text-sm">
      <h3 className="font-semibold">
        Hex {String(col).padStart(2, "0")}
        {String(row).padStart(2, "0")}
        {cell?.label && ` · ${cell.label}`}
      </h3>
      {tile && <p className="text-ink-700">{tile.name}</p>}
      {!cell && <p className="text-ink-500">{dm ? "No tile placed here yet." : "Unexplored."}</p>}

      {dm && cell && (
        <div className="space-y-2">
          <input className="input" placeholder="Label (visible when revealed)" value={label} onChange={(e) => setLabel(e.target.value)} />
          <textarea className="input min-h-20" placeholder="DM notes (never shown to players)" value={notes} onChange={(e) => setNotes(e.target.value)} />
          <select className="input" value={vis} onChange={(e) => setVis(e.target.value as Visibility)}>
            {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
              <option key={k} value={k}>
                {VIS_LABEL[k]}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={() => save.mutate(undefined)}>
            Save hex
          </button>
          <ErrorText error={save.error} />
        </div>
      )}

      {markers.length > 0 && (
        <ul className="space-y-1">
          {markers.map((m) => (
            <li key={m.id} className="flex items-center gap-2">
              <span className="flex-1">
                <span className="font-medium">{m.label}</span> <span className="text-ink-500">({m.kind})</span>
              </span>
              {dm && (
                <>
                  <select
                    className="input w-24 py-0.5 text-xs"
                    value={m.visibility}
                    onChange={(e) => setMarkerVis.mutate({ id: m.id, visibility: e.target.value as Visibility })}
                  >
                    {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
                      <option key={k} value={k}>
                        {VIS_LABEL[k]}
                      </option>
                    ))}
                  </select>
                  <button className="text-blood-600" onClick={() => delMarker.mutate(m.id)} aria-label="Remove marker">
                    ✕
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}

      {dm && (
        <div className="space-y-1 rounded border border-ink-700/20 p-2">
          <div className="text-xs font-semibold text-ink-500 uppercase">Add point of interest</div>
          <input className="input" placeholder="Name" value={mLabel} onChange={(e) => setMLabel(e.target.value)} />
          <div className="flex gap-1">
            <select className="input" value={mKind} onChange={(e) => setMKind(e.target.value as Marker["kind"])}>
              <option value="poi">Point of interest</option>
              <option value="settlement">Settlement</option>
              <option value="dungeon">Dungeon</option>
              <option value="landmark">Landmark</option>
            </select>
            <select className="input" value={mVis} onChange={(e) => setMVis(e.target.value as Visibility)}>
              {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
                <option key={k} value={k}>
                  {VIS_LABEL[k]}
                </option>
              ))}
            </select>
          </div>
          <button
            className="btn"
            disabled={!mLabel.trim()}
            onClick={() => addMarker.mutate(undefined, { onSuccess: () => setMLabel("") })}
          >
            Add
          </button>
          <ErrorText error={addMarker.error} />
        </div>
      )}

      {cell && (
        <div className="space-y-1">
          <div className="text-xs font-semibold text-ink-500 uppercase">Chronicle</div>
          {entries.data?.length === 0 && <p className="text-ink-500">Nothing recorded here yet.</p>}
          {entries.data?.map((e) => (
            <Link key={e.id} to={`/c/${cid}/journal?hex=${cell.id}#${e.id}`} className="block hover:text-moss-700">
              {e.title}
            </Link>
          ))}
          {(dm || cell.visibility === "revealed") && (
            <Link className="btn mt-1" to={`/c/${cid}/journal?compose=1&hex=${cell.id}`}>
              Write about this hex
            </Link>
          )}
        </div>
      )}
    </section>
  );
}
