import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useOutletContext, useSearchParams } from "react-router-dom";
import { GameIconSvg, MapPatternDefs, terrainFill } from "../art/MapArt";
import { MARKER_SYMBOLS, type MarkerSymbolId, SYMBOL_GROUPS, markerLook } from "../art/markers";
import { terrainArt } from "../art/terrain";
import { TileFeaturesSvg } from "../art/TileFeatures";
import HexMap, { type HexMapControls } from "../components/HexMap";
import PictureMap from "../components/PictureMap";
import { ErrorText } from "../components/ui";
import { KnownByPicker } from "../components/KnownBy";
import { HexRoll } from "../components/RandomTables";
import { TravelPanel, type Trip, tripClick, useTripRoute } from "../components/Travel";
import { api } from "../lib/api";
import { type Axial, axialToOffset, floodFill, key, line, offsetToAxial, parseHexLabel } from "../lib/hex";
import { useAction, useJournal, useMapView, useMaps, useSketches, useTiles, useWikiPages } from "../lib/queries";
import type { Campaign, Cell, MapSummary, MapView, Marker, MarkerVisibility, Sketch, Tile, Visibility } from "../lib/types";

type Mode = "paint" | "fill" | "place" | "select";
const VIS_LABEL: Record<Visibility, string> = { unknown: "Fogged", revealed: "Revealed", dm_only: "DM only" };
const MARKER_VIS_LABEL: Record<MarkerVisibility, string> = { ...VIS_LABEL, known: "Known to some" };
const ERASER = "__erase__";
const UNDO_DEPTH = 50;

/** Built-in tiles that are really places (village, town, ruins, dungeon entrance). They still
 *  draw on hexes already painted with them, but the palette leaves them out: a place goes on
 *  top of any terrain as a marker, with the Places tool. */
export const isPlaceTile = (t: Pick<Tile, "campaign_id" | "category">) => t.campaign_id === null && t.category === "Special";

/** One hex before or after an edit; null = no tile there. */
type HexState = { q: number; r: number; cell: Cell | null };

export default function MapPage() {
  const c = useOutletContext<Campaign>();
  const isDm = c.my_role !== "player";
  const maps = useMaps(c.id);
  const [params] = useSearchParams();
  const [chosenMap, setChosenMap] = useState<string | null>(params.get("map"));
  const mapId = maps.data?.find((m) => m.id === chosenMap)?.id ?? maps.data?.[0]?.id;
  const [preview, setPreview] = useState(false);
  const view = useMapView(mapId, preview);
  const sketches = useSketches(mapId, preview);
  // A route or suspected site being drawn (player cartography).
  const [drawing, setDrawing] = useState<Draft | null>(null);
  const [drawHint, setDrawHint] = useState("");
  // A journey being planned: start and destination hexes.
  const [trip, setTrip] = useState<Trip | null>(null);
  // Picture maps: the selected pin, and where a new or moved pin is being placed.
  const [pin, setPin] = useState<string | null>(params.get("pin"));
  const [placing, setPlacing] = useState<{ id?: string } | null>(null);
  const [newPinAt, setNewPinAt] = useState<{ x: number; y: number } | null>(null);
  // A hex to centre on once a map opened from a link has loaded.
  // Links from elsewhere (a wiki page's "On the map") open a map at a hex: ?map=<id>&at=q,r
  const pendingGoTo = useRef<Axial | null>(
    (([q, r]) => (Number.isInteger(q) && Number.isInteger(r) ? { q, r } : null))((params.get("at") ?? "").split(",").map((n) => (n === "" ? NaN : Number(n)))),
  );
  const [selected, setSelected] = useState<Set<string>>(() => (pendingGoTo.current ? new Set([key(pendingGoTo.current.q, pendingGoTo.current.r)]) : new Set()));
  const tiles = useTiles(c.id);
  const tileMap = useMemo(() => new Map((tiles.data ?? []).map((t) => [t.id, t])), [tiles.data]);
  const qc = useQueryClient();

  // Arriving from a link to a hex: show what's there rather than the paint tools.
  const [mode, setMode] = useState<Mode>(isDm && !params.get("at") ? "paint" : "select");
  const [tileId, setTileId] = useState<string | null>(null);
  const [rotation, setRotation] = useState(0);
  const [paintVis, setPaintVis] = useState<Visibility>("unknown");
  const [placeSymbol, setPlaceSymbol] = useState<MarkerSymbolId | null>(null);
  const [showCoords, setShowCoords] = useState(false);
  const mapControls = useRef<HexMapControls>(null);

  // Edits show at once (optimistic) and are saved in one request per stroke or fill.
  const [pending, setPending] = useState<Map<string, Cell | null>>(new Map());
  const stroke = useRef<Map<string, HexState>>(new Map()); // hexes in the stroke being drawn, with their "before"
  const [undo, setUndo] = useState<HexState[][]>([]);
  const [saveError, setSaveError] = useState<unknown>(null);

  const serverCells = view.data?.cells;
  const cells = useMemo(() => {
    if (!serverCells) return [];
    if (!pending.size) return serverCells;
    const byKey = new Map(serverCells.map((x) => [key(x.q, x.r), x]));
    for (const [k, cell] of pending) {
      if (cell) byKey.set(k, cell);
      else byKey.delete(k);
    }
    return [...byKey.values()];
  }, [serverCells, pending]);
  const tripRoute = useTripRoute(trip, cells, tileMap);
  const cellAt = useCallback(
    (q: number, r: number) => {
      const k = key(q, r);
      if (pending.has(k)) return pending.get(k) ?? undefined;
      return serverCells?.find((x) => x.q === q && x.r === r);
    },
    [pending, serverCells],
  );

  /** What a hex becomes under the current tool. */
  const applied = (a: Axial): Cell | null => {
    if (tileId === ERASER) return null;
    const before = cellAt(a.q, a.r);
    return {
      id: before?.id ?? `new-${a.q},${a.r}`,
      q: a.q,
      r: a.r,
      tile_id: tileId,
      rotation,
      visibility: before?.visibility ?? paintVis,
      label: before?.label ?? "",
      dm_notes: before?.dm_notes ?? "",
      revealed_at: before?.revealed_at ?? null,
    };
  };

  const save = async (changes: HexState[]) => {
    if (!mapId || !changes.length) return;
    const set = changes.filter((h) => h.cell).map(({ q, r, cell }) => ({
      q, r, tile_id: cell!.tile_id, rotation: cell!.rotation, visibility: cell!.visibility, label: cell!.label,
      dm_notes: cell!.dm_notes ?? "",
    }));
    const clear = changes.filter((h) => !h.cell).map(({ q, r }) => ({ q, r }));
    try {
      setSaveError(null);
      await api.post(`/maps/${mapId}/cells/batch`, { set, clear });
      await qc.invalidateQueries({ queryKey: ["map", mapId] });
    } catch (err) {
      setSaveError(err);
      await qc.invalidateQueries({ queryKey: ["map", mapId] });
    } finally {
      setPending((p) => {
        const n = new Map(p);
        for (const h of changes) n.delete(key(h.q, h.r));
        return n;
      });
    }
  };

  /** Show a set of changes now, save them, and remember how to take them back. */
  const commit = (after: HexState[], before: HexState[]) => {
    if (!after.length) return;
    setPending((p) => {
      const n = new Map(p);
      for (const h of after) n.set(key(h.q, h.r), h.cell);
      return n;
    });
    setUndo((u) => [...u.slice(-(UNDO_DEPTH - 1)), before]);
    void save(after);
  };

  const undoLast = () => {
    const last = undo.at(-1);
    if (!last) return;
    setUndo((u) => u.slice(0, -1));
    setPending((p) => {
      const n = new Map(p);
      for (const h of last) n.set(key(h.q, h.r), h.cell);
      return n;
    });
    void save(last);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && e.target.closest("input, textarea, select");
      if (!typing && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        undoLast();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const painting =
    view.data?.is_dm_view && mode === "paint" && tileId && !drawing
      ? {
          onHex: (a: Axial) => {
            const k = key(a.q, a.r);
            if (stroke.current.has(k)) return;
            const before = cellAt(a.q, a.r) ?? null;
            stroke.current.set(k, { q: a.q, r: a.r, cell: before });
            setPending((p) => new Map(p).set(k, applied(a)));
          },
          onEnd: () => {
            const before = [...stroke.current.values()];
            stroke.current = new Map();
            commit(before.map(({ q, r }) => ({ q, r, cell: applied({ q, r }) })), before);
          },
          onCancel: () => {
            const before = [...stroke.current.values()];
            stroke.current = new Map();
            setPending((p) => {
              const n = new Map(p);
              for (const h of before) n.delete(key(h.q, h.r));
              return n;
            });
          },
        }
      : undefined;

  const reveal = useAction(
    (reveal: boolean) =>
      api.post(`/maps/${mapId}/reveal`, {
        cells: [...selected].map((k) => {
          const [q, r] = k.split(",").map(Number);
          return { q, r };
        }),
        reveal,
      }),
    [["map", mapId]],
  );

  const addPlace = useAction(
    (a: Axial & { symbol: MarkerSymbolId }) => {
      const s = MARKER_SYMBOLS[a.symbol];
      // A place on an explored hex is as visible as the hex; elsewhere it starts as places do.
      const vis = cellAt(a.q, a.r)?.visibility ?? paintVis;
      return api.post<Marker>(`/maps/${mapId}/markers`, { q: a.q, r: a.r, kind: s.kind, symbol: a.symbol, label: s.label, visibility: vis });
    },
    [["map", mapId]],
  );

  const dmView = !!view.data?.is_dm_view;
  const onHexClick = (a: Axial, { shift }: { shift: boolean }) => {
    const k = key(a.q, a.r);
    if (trip && !drawing) {
      setTrip(tripClick(trip, a));
      setSelected(new Set([k]));
      return;
    }
    if (drawing) {
      // Players draw only on what they have explored; the server checks this too.
      if (!dmView && !cellAt(a.q, a.r)) {
        setDrawHint("You can only draw on hexes your party has explored.");
        return;
      }
      setDrawHint("");
      setDrawing((d) => {
        if (!d) return d;
        if (d.kind === "site") return { ...d, points: [a] };
        const last = d.points.at(-1);
        if (last && last.q === a.q && last.r === a.r) return d;
        const path = last ? line(last, a).slice(1) : [a];
        return { ...d, points: [...d.points, ...path] };
      });
      return;
    }
    if (dmView && mode === "place" && placeSymbol) {
      addPlace.mutate({ ...a, symbol: placeSymbol }, { onSuccess: () => setSelected(new Set([k])) });
      return;
    }
    if (dmView && mode === "fill" && tileId && view.data) {
      const start = cellAt(a.q, a.r);
      const target = start?.tile_id ?? null;
      const m = view.data.map;
      const region = floodFill(a, (h) => (cellAt(h.q, h.r)?.tile_id ?? null) === target, m.orientation, m.cols, m.rows);
      const before = region.map(({ q, r }) => ({ q, r, cell: cellAt(q, r) ?? null }));
      commit(region.map(({ q, r }) => ({ q, r, cell: applied({ q, r }) })), before);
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

  const openMap = (id: string, at?: Axial) => {
    setChosenMap(id);
    setSelected(at ? new Set([key(at.q, at.r)]) : new Set());
    setUndo([]);
    setDrawing(null);
    setPin(null);
    setPlacing(null);
    setNewPinAt(null);
    pendingGoTo.current = at ?? null;
  };
  const loadedMap = view.data?.map.id;
  const tilesReady = !!tiles.data;
  useEffect(() => {
    if (!pendingGoTo.current || loadedMap !== mapId || !tilesReady) return;
    const at = pendingGoTo.current;
    // Two frames: the map mounts and fits itself first, then we zoom in on the hex.
    const id = requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        if (!mapControls.current) return;
        pendingGoTo.current = null;
        mapControls.current.goTo(at, { zoom: true });
      }),
    );
    return () => cancelAnimationFrame(id);
  }, [loadedMap, mapId, tilesReady]);
  const movePin = useAction(
    ({ id, x, y }: { id: string; x: number; y: number }) => api.patch(`/markers/${id}`, { x, y }),
    [["map", mapId]],
  );

  const describe = (a: Axial) => {
    if (!view.data) return "";
    const [col, row] = axialToOffset(a, view.data.map.orientation);
    const cell = cellAt(a.q, a.r);
    const t = cell?.tile_id ? tileMap.get(cell.tile_id) : undefined;
    const here = view.data.markers.filter((m) => m.q === a.q && m.r === a.r).map((m) => m.label);
    const what = cell ? [cell.label, t?.name, dmView ? VIS_LABEL[cell.visibility] : ""].filter(Boolean).join(", ") : dmView ? "empty" : "unexplored";
    return `Hex ${String(col).padStart(2, "0")}${String(row).padStart(2, "0")}: ${what}${here.length ? `. ${here.join(", ")}` : ""}`;
  };

  if (maps.data && maps.data.length === 0)
    return <div className="p-8 text-ink-500">{isDm ? <NewMapForm cid={c.id} maps={[]} onCreated={setChosenMap} /> : "No map has been shared yet."}</div>;
  if (!view.data || !tiles.data) return <div className="p-8 text-ink-500">Loading map…</div>;
  const v = view.data;
  const allMaps = maps.data ?? [];
  const picker = <MapPicker maps={allMaps} current={v.map} isDm={isDm} cid={c.id} onChoose={(id) => openMap(id)} />;

  if (v.map.kind === "image") {
    const selPin = v.markers.find((m) => m.id === pin);
    return (
      <div className="flex h-full flex-col md:flex-row">
        <div className="relative min-h-[60vh] flex-1 md:min-h-0">
          <PictureMap
            map={v.map}
            markers={v.markers}
            selected={pin}
            onPin={(id) => (setPin(id), setNewPinAt(null))}
            onPlace={
              placing
                ? (x, y) => {
                    if (placing.id) movePin.mutate({ id: placing.id, x, y });
                    else setNewPinAt({ x, y });
                    setPlacing(null);
                  }
                : undefined
            }
          />
          {isDm && (
            <div className="absolute top-2 left-2 flex gap-2 text-xs">
              <label className="flex items-center gap-1 rounded-md border border-ink-700/20 bg-parchment-50/95 px-2.5 py-1.5 shadow-sm">
                <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> See what players see
              </label>
            </div>
          )}
        </div>
        <aside className="w-full space-y-3 overflow-y-auto border-t border-ink-700/20 bg-parchment-50 p-3 md:w-80 md:border-t-0 md:border-l">
          {picker}
          <ParentLink map={v.map} maps={allMaps} onOpen={openMap} />
          {dmView && (
            <div className="space-y-2 text-sm">
              <button className={`btn w-full justify-center ${placing && !placing.id ? "ring-2 ring-blood-600" : ""}`} onClick={() => (setPlacing(placing ? null : {}), setNewPinAt(null), setPin(null))}>
                {placing && !placing.id ? "Click the map where the pin goes…" : "+ Add pin"}
              </button>
              {placing?.id && <p className="text-xs text-blood-600">Click the map where the pin should move to.</p>}
              <ErrorText error={movePin.error} />
            </div>
          )}
          {newPinAt && dmView && (
            <MarkerForm key={`${newPinAt.x},${newPinAt.y}`} cid={c.id} map={v.map} maps={allMaps} at={newPinAt} onDone={(id) => (setNewPinAt(null), id && setPin(id))} />
          )}
          {selPin && (
            <section className="space-y-2 border-t border-ink-700/20 pt-3 text-sm">
              <MarkerRow cid={c.id} m={selPin} map={v.map} maps={allMaps} dm={dmView} onOpenMap={openMap} onMove={() => setPlacing({ id: selPin.id })} />
            </section>
          )}
          <PinList markers={v.markers} onPick={setPin} />
        </aside>
      </div>
    );
  }
  const single = selected.size === 1 ? [...selected][0] : null;
  const selCell = single ? cells.find((x) => key(x.q, x.r) === single) : undefined;
  const selAxial = single ? (([q, r]) => ({ q, r }))(single.split(",").map(Number)) : undefined;
  const closeUpHexes = new Set(
    allMaps.filter((m) => m.parent_map_id === v.map.id && m.parent_q !== null && m.parent_r !== null).map((m) => key(m.parent_q!, m.parent_r!)),
  );
  const pendingReviews = dmView ? (sketches.data ?? []).filter((x) => x.status === "submitted" && !x.mine).length : 0;
  const painterOn = dmView && (mode === "paint" || mode === "fill");

  return (
    <div className="flex h-full flex-col md:flex-row">
      <div className="relative min-h-[60vh] flex-1 md:min-h-0">
        <HexMap
          map={v.map}
          cells={cells}
          markers={v.markers}
          tiles={tileMap}
          dmView={dmView}
          selected={selected}
          showCoords={showCoords}
          onHexClick={onHexClick}
          painting={painting}
          describe={describe}
          controls={mapControls}
          sketches={sketches.data}
          draft={drawing ?? (tripRoute.route ? { kind: "route", points: tripRoute.route.hexes } : null)}
          closeUps={closeUpHexes}
        />
        <div className="absolute top-2 left-2 flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1 rounded-md border border-ink-700/20 bg-parchment-50/95 px-2.5 py-1.5 shadow-sm">
            <input type="checkbox" checked={showCoords} onChange={(e) => setShowCoords(e.target.checked)} /> Coordinates
          </label>
          {isDm && (
            <label className="flex items-center gap-1 rounded-md border border-ink-700/20 bg-parchment-50/95 px-2.5 py-1.5 shadow-sm">
              <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> See what players see
            </label>
          )}
          <GoToHex
            orientation={v.map.orientation}
            onGo={(a) => {
              setSelected(new Set([key(a.q, a.r)]));
              mapControls.current?.goTo(a);
            }}
          />
          <SavePicture controls={mapControls} dmView={dmView} />
          {dmView && (
            <button className="rounded-md border border-ink-700/20 bg-parchment-50/95 px-2.5 py-1.5 shadow-sm disabled:opacity-50" disabled={!undo.length} onClick={undoLast} title="Undo (Ctrl+Z)">
              ↶ Undo
            </button>
          )}
        </div>
        {painterOn && !drawing && (
          // On phones the tile palette sits under the map; this strip keeps the tiles within thumb reach.
          <div className="absolute inset-x-0 bottom-0 flex gap-1 overflow-x-auto bg-parchment-50/95 p-1 shadow md:hidden" aria-label="Tiles">
            <button
              className={`shrink-0 rounded border px-2 text-xs ${tileId === ERASER ? "ring-2 ring-blood-600" : "border-ink-700/20"}`}
              onClick={() => setTileId(tileId === ERASER ? null : ERASER)}
            >
              Eraser
            </button>
            {tiles.data.filter((t) => !isPlaceTile(t)).map((t) => (
              <button
                key={t.id}
                title={t.name}
                aria-pressed={tileId === t.id}
                onClick={() => setTileId(tileId === t.id ? null : t.id)}
                className={`flex w-12 shrink-0 flex-col overflow-hidden rounded border bg-parchment-50 text-[9px] leading-tight ${tileId === t.id ? "ring-2 ring-blood-600" : "border-ink-700/20"}`}
              >
                <TileSwatch tile={t} />
                <span className="w-full truncate px-0.5 text-ink-900">{t.name}</span>
              </button>
            ))}
          </div>
        )}
        {v.cells.length === 0 && !dmView && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <p className="rounded bg-parchment-50/90 px-4 py-2 font-display text-lg italic shadow">
              The map is blank. Go and explore.
            </p>
          </div>
        )}
      </div>

      <aside className="w-full space-y-3 overflow-y-auto border-t border-ink-700/20 bg-parchment-50 p-3 md:w-80 md:border-t-0 md:border-l">
        {picker}
        <ParentLink map={v.map} maps={allMaps} onOpen={openMap} />
        {dmView && pendingReviews > 0 && (
          <button
            className="w-full rounded border border-moss-600 px-2 py-1 text-left text-sm text-moss-700"
            onClick={() => document.getElementById("player-maps")?.scrollIntoView({ behavior: "smooth" })}
          >
            {pendingReviews} player map{pendingReviews === 1 ? "" : "s"} waiting for review ↓
          </button>
        )}
        {dmView && (
          <>
            <div className="grid grid-cols-4 gap-1" role="group" aria-label="Map tool">
              {(["paint", "fill", "place", "select"] as Mode[]).map((m) => (
                <button
                  key={m}
                  aria-pressed={mode === m}
                  className={`btn justify-center ${mode === m ? "is-on" : ""}`}
                  onClick={() => setMode(m)}
                >
                  {{ paint: "Paint", fill: "Fill", place: "Places", select: "Reveal" }[m]}
                </button>
              ))}
            </div>
            {mode === "place" ? (
              <PlacePanel symbol={placeSymbol} setSymbol={setPlaceSymbol} paintVis={paintVis} setPaintVis={setPaintVis} />
            ) : mode !== "select" ? (
              <PaintPanel
                tiles={tiles.data}
                tileId={tileId}
                setTileId={setTileId}
                rotation={rotation}
                setRotation={setRotation}
                paintVis={paintVis}
                setPaintVis={setPaintVis}
                cid={c.id}
                fill={mode === "fill"}
              />
            ) : (
              <div className="space-y-2 text-sm">
                <p className="text-ink-500">Click hexes to select; shift-click to select several.</p>
                <div className="flex gap-2">
                  <button className="btn btn-primary" disabled={!selected.size || reveal.isPending} onClick={() => reveal.mutate(true)}>
                    Reveal {selected.size || ""}
                  </button>
                  <button className="btn" disabled={!selected.size || reveal.isPending} onClick={() => reveal.mutate(false)}>
                    Fog
                  </button>
                  <button className="btn" disabled={!selected.size} onClick={() => setSelected(new Set())}>
                    Clear
                  </button>
                </div>
                <p className="text-xs text-ink-500">DM-only hexes are never revealed in bulk.</p>
              </div>
            )}
            <ErrorText error={saveError ?? reveal.error ?? addPlace.error} />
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
            maps={allMaps}
            parties={dmView ? v.markers.filter((m) => m.kind === "party") : []}
            onOpenMap={openMap}
          />
        )}
        <TravelPanel cid={c.id} map={v.map} dm={dmView} trip={trip} setTrip={setTrip} cells={cells} tiles={tileMap} />
        {!selAxial && !dmView && !drawing && <p className="text-sm text-ink-500">Tap a hex to see what is known about it.</p>}
        <Cartography
          mapId={v.map.id}
          sketches={sketches.data ?? []}
          dm={dmView}
          drawing={drawing}
          setDrawing={(d) => (setDrawing(d), setDrawHint(""))}
          hint={drawHint}
          onPick={(a) => {
            setSelected(new Set([key(a.q, a.r)]));
            mapControls.current?.goTo(a);
          }}
        />
        <KnownPlaces view={v} cells={cells} onPick={(a) => setSelected(new Set([key(a.q, a.r)]))} />
      </aside>
    </div>
  );
}

type Draft = { kind: Sketch["kind"]; points: Axial[] };

const SKETCH_STATUS: Record<Sketch["status"], string> = {
  draft: "draft",
  submitted: "waiting for a DM",
  accepted: "on the map",
  rejected: "sent back",
};

/**
 * Player cartography: routes and suspected sites. Players draw on explored hexes and send
 * them to the DMs; accepted ones show for everyone in the player ink, apart from DM-confirmed
 * markers. DMs review here, and can turn a suspected site into a real marker.
 */
function Cartography(props: {
  mapId: string;
  sketches: Sketch[];
  dm: boolean;
  drawing: Draft | null;
  setDrawing: (d: Draft | null) => void;
  hint: string;
  onPick: (a: Axial) => void;
}) {
  const { mapId, sketches, dm, drawing, setDrawing, hint, onPick } = props;
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const inv = [["map", mapId]];
  const create = useAction(async (submit: boolean) => {
    const s = await api.post<Sketch>(`/maps/${mapId}/sketches`, { kind: drawing!.kind, label, note, points: drawing!.points.map((a) => [a.q, a.r]), submit });
    // A DM's own sketch needs no review: it goes straight onto the players' map.
    if (dm) await api.post(`/sketches/${s.id}/review`, { accept: true });
    return s;
  }, inv);
  const submit = useAction(({ id, withdraw }: { id: string; withdraw?: boolean }) => api.post(`/sketches/${id}/submit${withdraw ? "?withdraw=true" : ""}`), inv, { concurrent: true });
  const remove = useAction((id: string) => api.del(`/sketches/${id}`), inv, { concurrent: true });
  const review = useAction(
    (b: { id: string; accept: boolean; note?: string; make_marker?: Marker["kind"] }) =>
      api.post(`/sketches/${b.id}/review`, { accept: b.accept, note: b.note ?? "", make_marker: b.make_marker ?? null }),
    inv,
    { concurrent: true },
  );

  const start = (kind: Sketch["kind"]) => {
    setLabel("");
    setNote("");
    setDrawing({ kind, points: [] });
  };
  const finish = (send: boolean) => create.mutate(send, { onSuccess: () => setDrawing(null) });
  const ready = !!drawing && label.trim() && (drawing.kind === "site" ? drawing.points.length === 1 : drawing.points.length >= 2);

  const mine = sketches.filter((s) => s.mine);
  const pending = dm ? sketches.filter((s) => s.status === "submitted" && !s.mine) : [];
  const accepted = sketches.filter((s) => s.status === "accepted" && !s.mine);
  const first = (s: Sketch) => ({ q: s.points[0][0], r: s.points[0][1] });

  return (
    <section id="player-maps" className="scroll-mt-2 space-y-2 border-t border-ink-700/20 pt-3 text-sm" aria-label="Player maps">
      <h3 className="font-semibold">Player maps</h3>
      {!drawing ? (
        <>
          <p className="text-xs text-ink-500">Routes and suspected places drawn by players. They show in the dashed accent ink, apart from what the DMs have confirmed.</p>
          <div className="flex gap-2">
            <button className="btn" onClick={() => start("route")}>
              Draw a route
            </button>
            <button className="btn" onClick={() => start("site")}>
              Mark a suspected site
            </button>
          </div>
        </>
      ) : (
        <div className="space-y-2 rounded border border-ink-700/20 p-2">
          <p className="text-xs text-ink-700">
            {drawing.kind === "route"
              ? `Click hexes along the way; gaps fill in. ${drawing.points.length} hex${drawing.points.length === 1 ? "" : "es"} so far.`
              : drawing.points.length
                ? "Click another hex to move it."
                : "Click the hex where you think it is."}
          </p>
          {hint && <p className="text-xs text-blood-600">{hint}</p>}
          <input className="input" aria-label="Sketch name" placeholder={drawing.kind === "route" ? "Name, e.g. Smugglers' path" : "What you suspect, e.g. Wolf den"} value={label} onChange={(e) => setLabel(e.target.value)} maxLength={120} />
          <textarea className="input min-h-14" aria-label="Sketch note" placeholder="How you know (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />
          <div className="flex flex-wrap gap-2">
            {drawing.kind === "route" && (
              <button className="btn" disabled={!drawing.points.length} onClick={() => setDrawing({ ...drawing, points: drawing.points.slice(0, -1) })}>
                Undo hex
              </button>
            )}
            <button className="btn btn-primary" disabled={!ready || create.isPending} onClick={() => finish(true)}>
              {dm ? "Show to players" : "Send to DMs"}
            </button>
            {!dm && (
              <button className="btn" disabled={!ready || create.isPending} onClick={() => finish(false)}>
                Keep as draft
              </button>
            )}
            <button className="btn" onClick={() => setDrawing(null)}>
              Cancel
            </button>
          </div>
          <ErrorText error={create.error} />
        </div>
      )}

      {pending.length > 0 && (
        <div className="space-y-1">
          <div className="text-xs font-semibold text-ink-500 uppercase">Waiting for review ({pending.length})</div>
          <ul className="space-y-2">
            {pending.map((s) => (
              <ReviewItem key={s.id} s={s} onPick={() => onPick(first(s))} review={review.mutate} busy={review.isPending} />
            ))}
          </ul>
        </div>
      )}

      {mine.length > 0 && (
        <div className="space-y-1">
          <div className="text-xs font-semibold text-ink-500 uppercase">Yours</div>
          <ul className="space-y-1">
            {mine.map((s) => (
              <li key={s.id} className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <button className="flex-1 text-left hover:text-moss-700" onClick={() => onPick(first(s))}>
                    {s.label} <span className="text-xs text-ink-500">({s.kind}, {SKETCH_STATUS[s.status]})</span>
                  </button>
                  {(s.status === "draft" || s.status === "rejected") && !dm && (
                    <button className="text-xs text-moss-700 underline" onClick={() => submit.mutate({ id: s.id })}>
                      Send
                    </button>
                  )}
                  {s.status === "submitted" && !dm && (
                    <button className="text-xs underline" onClick={() => submit.mutate({ id: s.id, withdraw: true })}>
                      Withdraw
                    </button>
                  )}
                  <button className="text-blood-600" aria-label={`Remove ${s.label}`} onClick={() => remove.mutate(s.id)}>
                    ✕
                  </button>
                </div>
                {s.review_note && <p className="text-xs text-ink-500 italic">DM: {s.review_note}</p>}
              </li>
            ))}
          </ul>
          <ErrorText error={submit.error ?? remove.error} />
        </div>
      )}

      {accepted.length > 0 && (
        <details>
          <summary className="cursor-pointer text-xs font-semibold text-ink-500 uppercase">From other players ({accepted.length})</summary>
          <ul className="mt-1 space-y-0.5">
            {accepted.map((s) => (
              <li key={s.id} className="flex items-center gap-2">
                <button className="flex-1 text-left hover:text-moss-700" onClick={() => onPick(first(s))}>
                  {s.label} <span className="text-xs text-ink-500">({s.kind}, by {s.author_name})</span>
                </button>
                {dm && (
                  <button className="text-blood-600" aria-label={`Remove ${s.label}`} onClick={() => remove.mutate(s.id)}>
                    ✕
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function ReviewItem(props: {
  s: Sketch;
  onPick: () => void;
  review: (b: { id: string; accept: boolean; note?: string; make_marker?: Marker["kind"] }) => void;
  busy: boolean;
}) {
  const { s, onPick, review, busy } = props;
  const [note, setNote] = useState("");
  return (
    <li className="space-y-1 rounded border border-ink-700/20 p-2">
      <button className="text-left font-medium hover:text-moss-700" onClick={onPick}>
        {s.label} <span className="text-xs font-normal text-ink-500">({s.kind}, by {s.author_name})</span>
      </button>
      {s.note && <p className="text-xs text-ink-700">{s.note}</p>}
      <input className="input py-0.5 text-xs" aria-label={`Note to ${s.author_name}`} placeholder="Note to the player (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="flex flex-wrap gap-1">
        <button className="btn btn-primary px-2 py-0.5 text-xs" disabled={busy} onClick={() => review({ id: s.id, accept: true, note })}>
          Accept
        </button>
        {s.kind === "site" && (
          <button className="btn px-2 py-0.5 text-xs" disabled={busy} onClick={() => review({ id: s.id, accept: true, note, make_marker: "poi" })} title="Accept and place a revealed point of interest here">
            Accept as marker
          </button>
        )}
        <button className="btn px-2 py-0.5 text-xs" disabled={busy} onClick={() => review({ id: s.id, accept: false, note })}>
          Send back
        </button>
      </div>
    </li>
  );
}

/** Jump to a hex by its four-digit label, as printed on the map (column then row). */
function GoToHex({ orientation, onGo }: { orientation: MapSummary["orientation"]; onGo: (a: Axial) => void }) {
  const [text, setText] = useState("");
  const parsed = parseHexLabel(text);
  return (
    <form
      className="flex items-center gap-1 rounded-md border border-ink-700/20 bg-parchment-50/95 px-2.5 py-1 shadow-sm"
      onSubmit={(e) => {
        e.preventDefault();
        if (parsed) onGo(offsetToAxial(parsed[0], parsed[1], orientation));
      }}
    >
      <input
        className="w-14 bg-transparent px-1 tabular-nums outline-none placeholder:text-ink-500"
        aria-label="Go to hex (column and row, e.g. 0712)"
        placeholder="0712"
        inputMode="numeric"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <button className="disabled:opacity-50" disabled={!parsed} title="Go to hex">
        Go
      </button>
    </form>
  );
}

function SavePicture({ controls, dmView }: { controls: React.RefObject<HexMapControls | null>; dmView: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const menu = useRef<HTMLDetailsElement>(null);
  const run = async (format: "png" | "svg") => {
    setBusy(true);
    setError(null);
    try {
      await controls.current?.exportImage(format);
      if (menu.current) menu.current.open = false;
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <details ref={menu} className="relative rounded bg-parchment-50/90 shadow">
      <summary className="cursor-pointer list-none px-2 py-1" title={dmView ? "Saves the DM view, secrets included. Tick See what players see for a copy to share." : "Saves the map as you see it"}>
        {busy ? "Saving…" : dmView ? "Save picture (DM view)" : "Save picture"}
      </summary>
      <div className="absolute z-10 mt-1 w-52 space-y-1 rounded border border-ink-700/20 bg-parchment-50 p-2 shadow">
        <button className="btn w-full justify-center" disabled={busy} onClick={() => run("png")}>
          PNG image
        </button>
        <button className="btn w-full justify-center" disabled={busy} onClick={() => run("svg")}>
          SVG (scales for print)
        </button>
        {dmView && <p className="text-ink-500">Includes DM-only hexes and markers.</p>}
        <ErrorText error={error} />
      </div>
    </details>
  );
}

/** Named hexes and points of interest as a plain list: quicker than hunting on the map, and usable without one. */
function KnownPlaces({ view, cells, onPick }: { view: MapView; cells: Cell[]; onPick: (a: Axial) => void }) {
  const places = [
    ...cells.filter((x) => x.label).map((x) => ({ q: x.q, r: x.r, name: x.label, kind: "hex" })),
    ...view.markers.map((m) => ({ q: m.q, r: m.r, name: m.label, kind: m.kind })),
  ].sort((a, b) => a.name.localeCompare(b.name));
  if (!places.length) return null;
  return (
    <details className="border-t border-ink-700/20 pt-3 text-sm">
      <summary className="cursor-pointer font-semibold">Places ({places.length})</summary>
      <ul className="mt-1 space-y-0.5">
        {places.map((p, i) => {
          const [col, row] = axialToOffset(p, view.map.orientation);
          return (
            <li key={i}>
              <button className="text-left hover:text-moss-700" onClick={() => onPick(p)}>
                {p.name} <span className="text-xs text-ink-500">({p.kind === "hex" ? "hex" : p.kind} {String(col).padStart(2, "0")}{String(row).padStart(2, "0")})</span>
              </button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function MapPicker(props: { maps: MapSummary[]; current: MapSummary; isDm: boolean; cid: string; onChoose: (id: string) => void }) {
  const { maps, current, isDm, cid, onChoose } = props;
  const [editing, setEditing] = useState(false);
  const [creating, setCreating] = useState(false);
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        {maps.length > 1 ? (
          <select className="input font-semibold" aria-label="Map" value={current.id} onChange={(e) => onChoose(e.target.value)}>
            {maps.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
                {isDm && !m.visible_to_players ? " (hidden)" : ""}
              </option>
            ))}
          </select>
        ) : (
          <h2 className="flex-1 text-lg font-semibold">{current.name}</h2>
        )}
        {isDm && (
          <>
            <button className="btn px-2" onClick={() => (setEditing(!editing), setCreating(false))} aria-expanded={editing} title="Map settings">
              <GameIconSvg name="cog" className="h-4 w-4" />
            </button>
            <button className="btn px-2" onClick={() => (setCreating(!creating), setEditing(false))} aria-expanded={creating} title="New map">
              +
            </button>
          </>
        )}
      </div>
      {isDm && !current.visible_to_players && <p className="text-xs text-ink-500">Hidden from players (prep map).</p>}
      {editing && <MapSettings key={current.id} map={current} cid={cid} onDone={() => setEditing(false)} />}
      {creating && <NewMapForm cid={cid} maps={maps} onCreated={(id) => (onChoose(id), setCreating(false))} />}
    </div>
  );
}

function MapSettings({ map, cid, onDone }: { map: MapSummary; cid: string; onDone: () => void }) {
  const [name, setName] = useState(map.name);
  const [cols, setCols] = useState(map.cols);
  const [rows, setRows] = useState(map.rows);
  const [visible, setVisible] = useState(map.visible_to_players);
  const save = useAction(() => api.patch(`/maps/${map.id}`, { name, cols, rows, visible_to_players: visible }), [["maps", cid], ["map", map.id]]);
  return (
    <div className="space-y-2 rounded border border-ink-700/20 p-2 text-sm">
      <label className="block">
        Name
        <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {map.kind === "hex" && <div className="flex gap-2">
        <label className="block">
          Columns
          <input className="input" type="number" min={1} max={200} value={cols} onChange={(e) => setCols(+e.target.value)} />
        </label>
        <label className="block">
          Rows
          <input className="input" type="number" min={1} max={200} value={rows} onChange={(e) => setRows(+e.target.value)} />
        </label>
      </div>}
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} /> Players can see this map
      </label>
      <button className="btn btn-primary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: onDone })}>
        Save
      </button>
      <ErrorText error={save.error} />
    </div>
  );
}

/** A new hex map, or a picture map (optionally a close-up of one hex on another map). */
function NewMapForm(props: {
  cid: string;
  maps: MapSummary[];
  onCreated: (id: string) => void;
  parent?: { map: MapSummary; at: Axial };
}) {
  const { cid, onCreated, parent } = props;
  const [name, setName] = useState("");
  const [kind, setKind] = useState<MapSummary["kind"]>(parent ? "image" : "hex");
  const [file, setFile] = useState<File | null>(null);
  const [visible, setVisible] = useState(false);
  const create = useAction(async () => {
    const image = kind === "image" && file ? await api.upload<{ id: string }>(`/campaigns/${cid}/media/maps`, file) : null;
    return api.post<MapSummary>(`/campaigns/${cid}/maps`, {
      name,
      kind,
      visible_to_players: visible,
      image_id: image?.id ?? null,
      ...(parent ? { parent_map_id: parent.map.id, parent_q: parent.at.q, parent_r: parent.at.r } : {}),
    });
  }, [["maps", cid]]);
  return (
    <div className="space-y-2 rounded border border-ink-700/20 p-2 text-sm">
      {parent && <p className="text-xs text-ink-500">A close-up of hex {hexLabel(parent.at, parent.map.orientation)} on {parent.map.name}.</p>}
      <input className="input" placeholder={kind === "image" ? "Map name, e.g. Thornwick town" : "Map name, e.g. Barrow (prep)"} value={name} onChange={(e) => setName(e.target.value)} aria-label="New map name" />
      {!parent && (
        <div className="flex gap-3" role="radiogroup" aria-label="Kind of map">
          <label className="flex items-center gap-1">
            <input type="radio" checked={kind === "hex"} onChange={() => setKind("hex")} /> Hex map
          </label>
          <label className="flex items-center gap-1">
            <input type="radio" checked={kind === "image"} onChange={() => setKind("image")} /> Picture with pins
          </label>
        </div>
      )}
      {kind === "image" && (
        <label className="block text-xs">
          Picture (PNG, JPEG or WebP, up to 4096 × 4096)
          <input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Map picture" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
      )}
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} /> Players can see it
      </label>
      <button
        className="btn btn-primary"
        disabled={!name.trim() || (kind === "image" && !file) || create.isPending}
        onClick={() => create.mutate(undefined, { onSuccess: (m) => onCreated(m.id) })}
      >
        Create map
      </button>
      <ErrorText error={create.error} />
    </div>
  );
}

const hexLabel = (a: Axial, o: MapSummary["orientation"]) => {
  const [col, row] = axialToOffset(a, o);
  return `${String(col).padStart(2, "0")}${String(row).padStart(2, "0")}`;
};

/** "Close-up of hex 0405 on World map": a way back up from a close-up. */
function ParentLink({ map, maps, onOpen }: { map: MapSummary; maps: MapSummary[]; onOpen: (id: string, at?: Axial) => void }) {
  const parent = maps.find((m) => m.id === map.parent_map_id);
  if (!parent || map.parent_q === null || map.parent_r === null) return null;
  const at = { q: map.parent_q, r: map.parent_r };
  return (
    <button className="text-left text-sm text-moss-700 hover:underline" onClick={() => onOpen(parent.id, at)}>
      ↖ Close-up of hex {hexLabel(at, parent.orientation)} on {parent.name}
    </button>
  );
}

function PinList({ markers, onPick }: { markers: Marker[]; onPick: (id: string) => void }) {
  if (!markers.length) return <p className="text-sm text-ink-500">No pins yet.</p>;
  return (
    <details open className="border-t border-ink-700/20 pt-3 text-sm">
      <summary className="cursor-pointer font-semibold">Pins ({markers.length})</summary>
      <ul className="mt-1 space-y-0.5">
        {[...markers]
          .sort((a, b) => a.label.localeCompare(b.label))
          .map((m) => (
            <li key={m.id}>
              <button className="text-left hover:text-moss-700" onClick={() => onPick(m.id)}>
                {m.label} <span className="text-xs text-ink-500">({markerLook(m).label}{m.visibility !== "revealed" ? `, ${MARKER_VIS_LABEL[m.visibility].toLowerCase()}` : ""})</span>
              </button>
            </li>
          ))}
      </ul>
    </details>
  );
}

/** Pick what a marker is: a grid of symbols grouped as settlements (largest first),
 *  dungeons and lairs, landmarks and the rest, plus the party. */
function SymbolPicker(props: { kind: Marker["kind"]; symbol: string | null; onPick: (kind: Marker["kind"], symbol: string | null) => void }) {
  const { kind, symbol, onPick } = props;
  const current = markerLook({ kind, symbol });
  // Open while nothing is picked yet; folds away once a symbol is chosen.
  const [open, setOpen] = useState(!symbol && kind !== "party");
  return (
    <details className="rounded border border-ink-700/20 px-2 py-1" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="flex cursor-pointer items-center gap-2 text-sm">
        <GameIconSvg name={current.icon} className="h-5 w-5" />
        <span>{current.label}</span>
        <span className="ml-auto text-xs text-ink-500">Change symbol</span>
      </summary>
      <SymbolGrid
        kind={kind}
        symbol={symbol}
        party
        onPick={(k, sym) => {
          onPick(k, sym);
          setOpen(false);
        }}
      />
    </details>
  );
}

/** The marker symbols as a grid of buttons, grouped like SYMBOL_GROUPS. */
function SymbolGrid(props: { kind?: Marker["kind"]; symbol: string | null; party?: boolean; onPick: (kind: Marker["kind"], symbol: MarkerSymbolId | null) => void }) {
  const { kind, symbol, party, onPick } = props;
  const entries = Object.entries(MARKER_SYMBOLS) as [MarkerSymbolId, (typeof MARKER_SYMBOLS)[MarkerSymbolId]][];
  const btn = (on: boolean) =>
    `flex h-9 w-9 items-center justify-center rounded border bg-parchment-50 text-ink-900 ${on ? "border-blood-600 ring-2 ring-blood-600" : "border-ink-700/20 hover:border-ink-700/60"}`;
  return (
    <div className="mt-1 space-y-2" role="radiogroup" aria-label="Marker symbol">
      {SYMBOL_GROUPS.map((g) => (
        <div key={g.kind}>
          <div className="mb-0.5 text-xs font-semibold text-ink-500 uppercase">{g.label}</div>
          <div className="flex flex-wrap gap-1">
            {entries
              .filter(([, s]) => s.kind === g.kind)
              .map(([id, s]) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={symbol === id}
                  aria-label={s.label}
                  title={s.label}
                  className={btn(symbol === id)}
                  onClick={() => onPick(s.kind, id)}
                >
                  <GameIconSvg name={s.icon} style={{ width: `${Math.round(14 + 8 * s.scale)}px`, height: `${Math.round(14 + 8 * s.scale)}px` }} />
                </button>
              ))}
            {party && g.kind === "poi" && (
              <button
                type="button"
                role="radio"
                aria-checked={kind === "party"}
                aria-label="The party"
                title="The party (moved after each session)"
                className={btn(kind === "party")}
                onClick={() => onPick("party", null)}
              >
                <GameIconSvg name="campfire" className="h-5 w-5" />
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

/** The Places tool: pick a town, dungeon, cave or landmark, then click hexes to put one on
 *  top of whatever terrain is there. Each click adds a marker named after the symbol. */
function PlacePanel(props: {
  symbol: MarkerSymbolId | null;
  setSymbol: (s: MarkerSymbolId | null) => void;
  paintVis: Visibility;
  setPaintVis: (v: Visibility) => void;
}) {
  return (
    <div className="space-y-3 text-sm">
      <div>
        <div className="mb-1 text-xs font-semibold text-ink-500 uppercase">Places on unpainted hexes start</div>
        <select className="input" value={props.paintVis} onChange={(e) => props.setPaintVis(e.target.value as Visibility)}>
          {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
            <option key={k} value={k}>
              {VIS_LABEL[k]}
            </option>
          ))}
        </select>
      </div>
      <SymbolGrid symbol={props.symbol} onPick={(_, id) => props.setSymbol(id === props.symbol ? null : id)} />
      <p className="text-xs text-ink-500">
        {props.symbol
          ? "Click a hex to put it there. It takes the hex's visibility; click it afterwards to rename it or add links."
          : "Pick a place, then click hexes to put it on top of the terrain."}
      </p>
    </div>
  );
}

/** One marker or pin: what it is, where it leads, and (for DMs) its controls. */
function MarkerRow(props: {
  cid: string;
  m: Marker;
  map: MapSummary;
  maps: MapSummary[];
  dm: boolean;
  onOpenMap: (id: string) => void;
  onMove?: () => void;
}) {
  const { cid, m, map, maps, dm, onOpenMap, onMove } = props;
  const [editing, setEditing] = useState(false);
  const inv = [["map", map.id]];
  const setVis = useAction((visibility: MarkerVisibility) => api.patch(`/markers/${m.id}`, { visibility }), inv);
  const del = useAction(() => api.del(`/markers/${m.id}`), inv);
  if (editing) return <MarkerForm cid={cid} map={map} maps={maps} marker={m} onDone={() => setEditing(false)} />;
  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <span className="flex-1">
          <span className="font-medium">{m.label}</span> <span className="text-ink-500">({markerLook(m).label.toLowerCase()})</span>
        </span>
        {dm && (
          <>
            <select className="input w-24 py-0.5 text-xs" aria-label={`Who can see ${m.label}`} value={m.visibility} onChange={(e) => setVis.mutate(e.target.value as MarkerVisibility)}>
              {(Object.keys(MARKER_VIS_LABEL) as MarkerVisibility[]).map((k) => (
                <option key={k} value={k}>
                  {MARKER_VIS_LABEL[k]}
                </option>
              ))}
            </select>
            <button className="text-blood-600" onClick={() => del.mutate(undefined)} aria-label={`Remove ${m.label}`}>
              ✕
            </button>
          </>
        )}
      </div>
      {m.description && <p className="text-xs whitespace-pre-line text-ink-700">{m.description}</p>}
      <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
        {m.link_map_id && (
          <button className="text-moss-700 underline" onClick={() => onOpenMap(m.link_map_id!)}>
            Open map: {m.link_map_name}
          </button>
        )}
        {m.link_entry_id && (
          <Link className="text-moss-700 underline" to={`/c/${cid}/journal#${m.link_entry_id}`}>
            Read: {m.link_entry_title}
          </Link>
        )}
        {m.link_page_id && (
          <Link className="text-moss-700 underline" to={`/c/${cid}/wiki/${m.link_page_id}`}>
            Wiki: {m.link_page_title}
          </Link>
        )}
        {dm && (
          <button className="underline" onClick={() => setEditing(true)}>
            Edit
          </button>
        )}
        {dm && onMove && (
          <button className="underline" onClick={onMove}>
            Move
          </button>
        )}
      </div>
      <ErrorText error={setVis.error ?? del.error} />
    </div>
  );
}

/** Create a marker (at a hex or a spot on a picture) or edit one, with its links. DMs only. */
function MarkerForm(props: {
  cid: string;
  map: MapSummary;
  maps: MapSummary[];
  marker?: Marker;
  at?: Axial | { x: number; y: number };
  onDone: (id?: string) => void;
}) {
  const { cid, map, maps, marker, at, onDone } = props;
  const [label, setLabel] = useState(marker?.label ?? "");
  const [kind, setKind] = useState<Marker["kind"]>(marker?.kind ?? "poi");
  const [symbol, setSymbol] = useState<string | null>(marker?.symbol ?? null);
  const [vis, setVis] = useState<MarkerVisibility>(marker?.visibility ?? "unknown");
  const [knownBy, setKnownBy] = useState<string[]>(marker?.known_by ?? []);
  const [description, setDescription] = useState(marker?.description ?? "");
  const [linkMap, setLinkMap] = useState(marker?.link_map_id ?? "");
  const [linkEntry, setLinkEntry] = useState(marker?.link_entry_id ?? "");
  const [linkPage, setLinkPage] = useState(marker?.link_page_id ?? "");
  const entries = useJournal(cid);
  const pages = useWikiPages(cid);
  const body = {
    label, kind, symbol, visibility: vis, description, known_by: knownBy,
    link_map_id: linkMap || null, link_entry_id: linkEntry || null, link_page_id: linkPage || null,
  };
  const save = useAction(
    () => (marker ? api.patch<Marker>(`/markers/${marker.id}`, body) : api.post<Marker>(`/maps/${map.id}/markers`, { ...body, ...at })),
    [["map", map.id]],
  );
  return (
    <div className="space-y-1 rounded border border-ink-700/20 p-2 text-sm">
      <div className="text-xs font-semibold text-ink-500 uppercase">{marker ? "Edit marker" : map.kind === "image" ? "New pin" : "Add point of interest"}</div>
      <input className="input" aria-label="Marker name" placeholder="Name" value={label} onChange={(e) => setLabel(e.target.value)} />
      <SymbolPicker
        kind={kind}
        symbol={symbol}
        onPick={(k, sym) => {
          setKind(k);
          setSymbol(sym);
        }}
      />
      <div className="flex gap-1">
        <select className="input" aria-label="Who can see the marker" value={vis} onChange={(e) => setVis(e.target.value as MarkerVisibility)}>
          {(Object.keys(MARKER_VIS_LABEL) as MarkerVisibility[]).map((k) => (
            <option key={k} value={k}>
              {MARKER_VIS_LABEL[k]}
            </option>
          ))}
        </select>
      </div>
      {vis === "known" && <KnownByPicker cid={cid} value={knownBy} onChange={setKnownBy} />}
      <textarea className="input min-h-12" aria-label="Marker description" placeholder="Description (players see it once revealed)" value={description} onChange={(e) => setDescription(e.target.value)} />
      <select className="input" aria-label="Links to map" value={linkMap} onChange={(e) => setLinkMap(e.target.value)}>
        <option value="">No linked map</option>
        {maps
          .filter((m) => m.id !== map.id)
          .map((m) => (
            <option key={m.id} value={m.id}>
              Opens: {m.name}
              {!m.visible_to_players ? " (hidden)" : ""}
            </option>
          ))}
      </select>
      <select className="input" aria-label="Links to chronicle entry" value={linkEntry} onChange={(e) => setLinkEntry(e.target.value)}>
        <option value="">No linked chronicle entry</option>
        {entries.data?.map((e) => (
          <option key={e.id} value={e.id}>
            Chronicle: {e.title}
          </option>
        ))}
      </select>
      <select className="input" aria-label="Links to wiki page" value={linkPage} onChange={(e) => setLinkPage(e.target.value)}>
        <option value="">No linked wiki page</option>
        {pages.data
          ?.filter((p) => p.page_type !== "folder")
          .map((p) => (
            <option key={p.id} value={p.id}>
              Wiki: {p.title}
              {p.visibility !== "players" ? ` (${p.visibility === "dm" ? "DM only" : "draft"})` : ""}
            </option>
          ))}
      </select>
      <p className="text-xs text-ink-500">Players only see a link if they can open what it points to.</p>
      <div className="flex gap-2">
        <button className="btn btn-primary" disabled={!label.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: (m) => onDone(m.id) })}>
          {marker ? "Save" : "Add"}
        </button>
        <button className="btn" onClick={() => onDone()}>
          Cancel
        </button>
      </div>
      <ErrorText error={save.error} />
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
  fill?: boolean;
}) {
  const groups = useMemo(() => {
    const g = new Map<string, Tile[]>();
    for (const t of props.tiles) if (!isPlaceTile(t)) g.set(t.category, [...(g.get(t.category) ?? []), t]);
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
      <svg width={0} height={0} className="absolute" aria-hidden>
        <defs>
          <MapPatternDefs />
        </defs>
      </svg>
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
                className={`flex flex-col overflow-hidden rounded border bg-parchment-50 text-[10px] leading-tight ${
                  props.tileId === t.id ? "border-blood-600 ring-2 ring-blood-600" : "border-ink-700/20"
                }`}
              >
                <TileSwatch tile={t} />
                <span className="truncate px-0.5 py-0.5 text-ink-900">{t.name}</span>
              </button>
            ))}
          </div>
        </div>
      ))}
      <p className="text-xs text-ink-500">Towns, dungeons, ruins and other places go on top of the terrain: use the Places tool.</p>
      <CustomTileForm cid={props.cid} />
      {!props.tileId && (
        <p className="text-xs text-ink-500">
          {props.fill ? "Pick a tile, then click a hex to fill the matching area around it." : "Pick a tile, then click or drag across hexes to paint. Hold Space (or use two fingers) to pan."}
        </p>
      )}
    </div>
  );
}

/** The tile as it appears on the map: themed fill and hatching, with its icon or glyph. */
function TileSwatch({ tile: t }: { tile: Tile }) {
  const art = t.image_id ? null : terrainArt(t);
  return (
    <span
      className="relative flex h-9 items-center justify-center overflow-hidden text-ink-900"
      style={{ background: terrainFill(t.color) }}
    >
      {art?.hatch && (
        <svg className="absolute inset-0 h-full w-full" aria-hidden>
          <rect width="100%" height="100%" fill={`url(#hatch-${art.hatch})`} />
        </svg>
      )}
      {t.image_id ? (
        <img src={`/api/media/${t.image_id}`} alt="" className="h-full w-full object-cover" />
      ) : art?.image ? (
        <img src={art.image} alt="" className="relative h-full w-full scale-[1.7] object-cover" />
      ) : art?.icon ? (
        <GameIconSvg name={art.icon} className="relative h-6 w-6 opacity-90" />
      ) : (
        <span className="relative text-base">{t.glyph}</span>
      )}
      {art?.features && (
        <svg className="absolute inset-0 h-full w-full" viewBox="-34 -22 68 44" preserveAspectRatio="xMidYMid slice" aria-hidden>
          <TileFeaturesSvg f={art.features} size={40} o="pointy" />
        </svg>
      )}
    </span>
  );
}

function CustomTileForm({ cid }: { cid: string }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("Custom");
  const [color, setColor] = useState("#a0a0a0");
  const [file, setFile] = useState<File | null>(null);
  const [dmOnly, setDmOnly] = useState(false);
  const create = useAction(async () => {
    const image = file ? await api.upload<{ id: string }>(`/campaigns/${cid}/media/tiles`, file) : null;
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "tile";
    return api.post(`/campaigns/${cid}/tiles`, {
      key: `${slug}-${Date.now().toString(36)}`,
      name,
      category,
      color,
      image_id: image?.id ?? null,
      dm_only: dmOnly,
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
      <input className="input" aria-label="Tile name" placeholder="Tile name" value={name} onChange={(e) => setName(e.target.value)} />
      <div className="flex gap-2">
        <input className="input" aria-label="Tile category" placeholder="Category" value={category} onChange={(e) => setCategory(e.target.value)} />
        <input type="color" aria-label="Tile colour" value={color} onChange={(e) => setColor(e.target.value)} className="h-8 w-10" />
      </div>
      <input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Tile picture" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <label className="flex items-center gap-2 text-xs">
        <input type="checkbox" checked={dmOnly} onChange={(e) => setDmOnly(e.target.checked)} /> Secret: players only see it once a hex using it is revealed
      </label>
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

function HexInspector(props: {
  cid: string;
  view: MapView;
  at: Axial;
  cell?: Cell;
  markers: Marker[];
  tile?: Tile;
  maps: MapSummary[];
  /** DMs: party markers on this map, which can be moved here. */
  parties: Marker[];
  onOpenMap: (id: string, at?: Axial) => void;
}) {
  const { cid, view, at, cell, markers, tile, maps, parties, onOpenMap } = props;
  const [adding, setAdding] = useState(false);
  const [newCloseUp, setNewCloseUp] = useState(false);
  const closeUps = maps.filter((m) => m.parent_map_id === view.map.id && m.parent_q === at.q && m.parent_r === at.r);
  const dm = view.is_dm_view;
  const mapId = view.map.id;
  const [col, row] = axialToOffset(at, view.map.orientation);
  const [label, setLabel] = useState(cell?.label ?? "");
  const [notes, setNotes] = useState(cell?.dm_notes ?? "");
  const [vis, setVis] = useState<Visibility>(cell?.visibility ?? "unknown");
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
  const moveParty = useAction((id: string) => api.patch(`/markers/${id}`, { q: at.q, r: at.r }), inv, { concurrent: true });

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
          <input className="input" aria-label="Hex label" placeholder="Label (visible when revealed)" value={label} onChange={(e) => setLabel(e.target.value)} />
          <textarea className="input min-h-20" aria-label="DM notes" placeholder="DM notes (never shown to players)" value={notes} onChange={(e) => setNotes(e.target.value)} />
          <select className="input" aria-label="Who can see this hex" value={vis} onChange={(e) => setVis(e.target.value as Visibility)}>
            {(Object.keys(VIS_LABEL) as Visibility[]).map((k) => (
              <option key={k} value={k}>
                {VIS_LABEL[k]}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
            Save hex
          </button>
          <ErrorText error={save.error} />
        </div>
      )}

      {dm && view.map.kind === "hex" && <HexRoll cid={cid} mapId={mapId} q={at.q} r={at.r} />}

      {markers.length > 0 && (
        <ul className="space-y-2">
          {markers.map((m) => (
            <li key={m.id}>
              <MarkerRow cid={cid} m={m} map={view.map} maps={maps} dm={dm} onOpenMap={onOpenMap} />
            </li>
          ))}
        </ul>
      )}

      {closeUps.length > 0 && (
        <div className="space-y-0.5">
          <div className="text-xs font-semibold text-ink-500 uppercase">Close-up maps</div>
          {closeUps.map((m) => (
            <button key={m.id} className="block text-left text-moss-700 hover:underline" onClick={() => onOpenMap(m.id)}>
              {m.name}
              {dm && !m.visible_to_players ? " (hidden)" : ""}
            </button>
          ))}
        </div>
      )}

      {dm && parties.some((p) => p.q !== at.q || p.r !== at.r) && (
        <div className="flex flex-wrap gap-1">
          {parties
            .filter((p) => p.q !== at.q || p.r !== at.r)
            .map((p) => (
              <button key={p.id} className="btn px-2 py-0.5 text-xs" disabled={moveParty.isPending} onClick={() => moveParty.mutate(p.id)}>
                Move {p.label} here
              </button>
            ))}
          <ErrorText error={moveParty.error} />
        </div>
      )}

      {dm && (
        <div className="flex flex-wrap gap-2">
          {!adding && (
            <button className="btn" onClick={() => setAdding(true)}>
              + Point of interest
            </button>
          )}
          {!newCloseUp && (
            <button className="btn" onClick={() => setNewCloseUp(true)}>
              + Close-up map
            </button>
          )}
        </div>
      )}
      {dm && adding && <MarkerForm cid={cid} map={view.map} maps={maps} at={at} onDone={() => setAdding(false)} />}
      {dm && newCloseUp && (
        <NewMapForm cid={cid} maps={maps} parent={{ map: view.map, at }} onCreated={(id) => (setNewCloseUp(false), onOpenMap(id))} />
      )}

      {cell && <HexWiki cid={cid} cell={cell} dm={dm} />}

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

/** Wiki pages that mention this hex, and a way to catch up on what happened around it. */
function HexWiki({ cid, cell, dm }: { cid: string; cell: Cell; dm: boolean }) {
  const pages = useWikiPages(cid, { links_to: `hex:${cell.id}` });
  const known = dm || cell.visibility === "revealed";
  if (!known) return null;
  return (
    <div className="space-y-1">
      {!!pages.data?.length && (
        <>
          <div className="text-xs font-semibold text-ink-500 uppercase">In the wiki</div>
          {pages.data.map((p) => (
            <Link key={p.id} to={`/c/${cid}/wiki/${p.id}`} className="block hover:text-moss-700">
              {p.title}
              {p.visibility !== "players" && <span className="text-xs text-ink-500"> ({p.visibility === "dm" ? "DM only" : "draft"})</span>}
            </Link>
          ))}
        </>
      )}
      <Link className="block text-xs text-moss-700 underline" to={`/c/${cid}/catchup?hex=${cell.id}`}>
        What happened around here
      </Link>
    </div>
  );
}
