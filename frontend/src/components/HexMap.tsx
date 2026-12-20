import { memo, type Ref, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { MapArtDefs, terrainFill } from "../art/MapArt";
import { TILE_IMAGE_HEX, terrainArt } from "../art/terrain";
import { TileFeaturesSvg } from "../art/TileFeatures";
import { MarkerBadge } from "./MarkerBadge";
import { mediaUrl } from "../lib/api";
import { download, fileStem, fitSize, standaloneSvg, svgToPng } from "../lib/exportSvg";
import {
  type Axial,
  axialToOffset,
  corners,
  inBounds,
  key,
  line,
  neighbours,
  offsetToAxial,
  pixelToAxial,
  routeRuns,
  toPixel,
  visibleRange,
} from "../lib/hex";
import type { Cell, MapSummary, Marker, Sketch, Tile } from "../lib/types";

const SIZE = 40; // hex radius in SVG units
// Woodcut style (src/art): every colour comes from the active theme. Tile colours are
// blended into the theme's map colour, so terrain stays recognisable but each colourway
// gets its own feel. Uploaded tile images are drawn as-is.
const FOG = "var(--th-fog)";
const GRID = "color-mix(in oklab, var(--th-t700) 22%, transparent)";
const FOG_EDGE = "color-mix(in oklab, var(--th-t700) 30%, transparent)";
const SELECT = "var(--th-d600)";
const INK = "var(--th-t900)";
const EDGE = "color-mix(in oklab, var(--th-t900) 55%, transparent)";
const RIM = "rgba(0,0,0,0.22)";
const HALO = "color-mix(in oklab, var(--th-s50) 85%, transparent)";
/** Where terrain icons sit in a hex: [dx, dy, size as a fraction of the hex radius]. */
const ICON_SPOTS = { 1: [[0, 0, 0.9]], 2: [[-10, -7, 0.66], [10, 7, 0.66]] } as const;
// Below these on-screen hex sizes (px) we skip detail nobody could read anyway.
const MIN_PX_LABELS = 26;
const MIN_PX_GLYPHS = 12;
const MIN_PX_EMPTY_GRID = 7;
// Tile pictures (painted built-in art, uploaded images) are the map's look, not detail,
// so they stay on until hexes are tiny.
const MIN_PX_PICTURES = 5;

interface Props {
  map: MapSummary;
  cells: Cell[];
  markers: Marker[];
  tiles: Map<string, Tile>;
  dmView: boolean;
  selected: Set<string>;
  showCoords: boolean;
  onHexClick: (a: Axial, ev: { shift: boolean }) => void;
  /** Set while a painting tool is active: dragging paints instead of panning. */
  painting?: {
    onHex: (a: Axial) => void; // each new hex under the brush
    onEnd: () => void; // stroke finished: save it
    onCancel: () => void; // second finger arrived (a pinch, not a stroke): drop it
  };
  /** Spoken to screen readers when the keyboard cursor moves. */
  describe?: (a: Axial) => string;
  /** Player cartography: routes and suspected sites, drawn in their own hand-drawn style. */
  sketches?: Sketch[];
  /** Hexes ("q,r") that have a close-up map the viewer can open. */
  closeUps?: Set<string>;
  /** The route or site being drawn right now. */
  draft?: { kind: Sketch["kind"]; points: Axial[] } | null;
  /** Actions the page can trigger: saving a picture, jumping to a hex. */
  controls?: Ref<HexMapControls>;
}

export interface HexMapControls {
  /** Download the whole map as the viewer sees it (never more than the API sent). */
  exportImage: (format: "png" | "svg") => Promise<void>;
  /** Move the keyboard cursor to a hex and scroll it into view; zoom also brings it up close. */
  goTo: (a: Axial, opts?: { zoom?: boolean }) => void;
}

interface View {
  x: number;
  y: number;
  w: number;
  h: number;
}

export default function HexMap(props: Props) {
  const { map, cells, markers, tiles, dmView, selected, showCoords, onHexClick, painting, describe, controls, sketches, draft, closeUps } = props;
  const o = map.orientation;
  const hexPoints = useMemo(() => corners(SIZE, o).map((p) => p.join(",")).join(" "), [o]);
  // Inset outline whose outer edge meets the hex edge: a cheap bevel with no clip-path.
  const rimPoints = useMemo(() => corners(SIZE - 2.5, o).map((p) => p.join(",")).join(" "), [o]);
  const cellByKey = useMemo(() => new Map(cells.map((c) => [key(c.q, c.r), c])), [cells]);

  // Fit the content on first load / when the map changes.
  const bounds = useMemo(() => {
    const pts = (dmView || cells.length === 0 ? corners4(map.cols, map.rows, o) : cells).map((a) => toPixel(a, SIZE, o));
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const pad = SIZE * 3;
    return {
      x: Math.min(...xs) - pad,
      y: Math.min(...ys) - pad,
      w: Math.max(...xs) - Math.min(...xs) + pad * 2,
      h: Math.max(...ys) - Math.min(...ys) + pad * 2,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map.id, map.cols, map.rows, dmView, cells.length === 0]);

  const [view, setView] = useState<View>(bounds);
  useEffect(() => setView(bounds), [bounds]);
  // While saving a picture the whole map is drawn at full detail, then the view goes back.
  const [exportBox, setExportBox] = useState<View | null>(null);
  const shown = exportBox ?? view;

  const svgRef = useRef<SVGSVGElement>(null);
  const [pxPerUnit, setPxPerUnit] = useState(1);
  useEffect(() => {
    const r = svgRef.current?.getBoundingClientRect();
    if (r && r.width) setPxPerUnit(Math.min(r.width / view.w, r.height / view.h));
  }, [view.w, view.h]);
  const hexPx = SIZE * pxPerUnit;

  // Which part of the grid is on screen, in coarse steps so panning doesn't re-render every frame.
  const range = useMemo(() => {
    const step = SIZE * 4;
    const snap = (n: number) => Math.floor(n / step) * step;
    const v = { x: snap(shown.x) - step, y: snap(shown.y) - step, w: shown.w + step * 3, h: shown.h + step * 3 };
    return { ...visibleRange(v, SIZE, o, map.cols, map.rows), box: v };
  }, [shown.x, shown.y, shown.w, shown.h, o, map.cols, map.rows]);

  // ---- pointer input: pan, pinch-zoom, click, paint strokes --------------------------------

  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const dragged = useRef(0);
  const pinch = useRef<number | null>(null);
  const stroke = useRef<{ last: Axial | null; active: boolean }>({ last: null, active: false });
  const spaceHeld = useRef(false);

  const toSvg = useCallback((clientX: number, clientY: number, v: View) => {
    const r = svgRef.current!.getBoundingClientRect();
    const scale = Math.max(v.w / r.width, v.h / r.height);
    const ox = v.x + (v.w - r.width * scale) / 2;
    const oy = v.y + (v.h - r.height * scale) / 2;
    return { x: ox + (clientX - r.left) * scale, y: oy + (clientY - r.top) * scale, scale };
  }, []);

  const hexAt = (clientX: number, clientY: number): Axial => {
    const p = toSvg(clientX, clientY, view);
    return pixelToAxial(p.x, p.y, SIZE, o);
  };

  const zoomAt = useCallback(
    (clientX: number, clientY: number, factor: number) =>
      setView((v) => {
        const p = toSvg(clientX, clientY, v);
        const w = Math.min(Math.max(v.w * factor, SIZE * 6), Math.max(bounds.w, bounds.h) * 3);
        const f = w / v.w;
        return { x: p.x - (p.x - v.x) * f, y: p.y - (p.y - v.y) * f, w, h: v.h * f };
      }),
    [toSvg, bounds.w, bounds.h],
  );

  useEffect(() => {
    const el = svgRef.current!;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomAt(e.clientX, e.clientY, Math.exp(e.deltaY * 0.0015));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  const paintTo = (a: Axial) => {
    const s = stroke.current;
    const path = s.last ? line(s.last, a).slice(1) : [a];
    for (const h of path) if (inBounds(h, o, map.cols, map.rows)) painting?.onHex(h);
    s.last = a;
  };

  const onPointerDown = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    dragged.current = 0;
    pinch.current = null;
    if (pointers.current.size === 2 && stroke.current.active) {
      stroke.current = { last: null, active: false };
      painting?.onCancel();
      return;
    }
    const panButton = e.button === 1 || spaceHeld.current;
    if (painting && pointers.current.size === 1 && e.button === 0 && !panButton) {
      stroke.current = { last: null, active: true };
      svgRef.current!.setPointerCapture(e.pointerId);
      paintTo(hexAt(e.clientX, e.clientY));
    }
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const prev = pointers.current.get(e.pointerId);
    if (!prev) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (stroke.current.active) {
      paintTo(hexAt(e.clientX, e.clientY));
      return;
    }
    // Capture only once the pointer actually drags, so a plain tap still clicks the hex under it.
    if (dragged.current > 4 && !svgRef.current!.hasPointerCapture(e.pointerId))
      svgRef.current!.setPointerCapture(e.pointerId);
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch.current) zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, pinch.current / d);
      pinch.current = d;
      dragged.current += 10;
    }
    const dx = (e.clientX - prev.x) / pointers.current.size;
    const dy = (e.clientY - prev.y) / pointers.current.size;
    dragged.current += Math.abs(dx) + Math.abs(dy);
    setView((v) => {
      const { scale } = toSvg(e.clientX, e.clientY, v);
      return { ...v, x: v.x - dx * scale, y: v.y - dy * scale };
    });
  };

  const onPointerUp = (e: React.PointerEvent) => {
    const wasDown = pointers.current.has(e.pointerId);
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    if (stroke.current.active) {
      stroke.current = { last: null, active: false };
      painting?.onEnd();
      return;
    }
    if (wasDown && e.type === "pointerup" && dragged.current <= 6 && pointers.current.size === 0) {
      const a = hexAt(e.clientX, e.clientY);
      if (inBounds(a, o, map.cols, map.rows) || cellByKey.has(key(a.q, a.r))) {
        setCursor(a);
        onHexClick(a, { shift: e.shiftKey || e.metaKey || e.ctrlKey });
      }
    }
  };

  // ---- keyboard: a cursor hex moved with the arrow keys -------------------------------------

  const [cursor, setCursor] = useState<Axial | null>(null);
  const [focused, setFocused] = useState(false);
  const [announce, setAnnounce] = useState("");

  const centreOn = (a: Axial) => {
    const [x, y] = toPixel(a, SIZE, o);
    setView((v) =>
      x < v.x + SIZE || x > v.x + v.w - SIZE || y < v.y + SIZE || y > v.y + v.h - SIZE
        ? { ...v, x: x - v.w / 2, y: y - v.h / 2 }
        : v,
    );
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === " " && painting) spaceHeld.current = true;
    const start = cursor ?? (cells[0] ? { q: cells[0].q, r: cells[0].r } : offsetToAxial(0, 0, o));
    const [c, r] = axialToOffset(start, o);
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    };
    if (moves[e.key]) {
      e.preventDefault();
      const [dc, dr] = moves[e.key];
      const next = offsetToAxial(c + dc, r + dr, o);
      if (!dmView || inBounds(next, o, map.cols, map.rows)) {
        setCursor(next);
        centreOn(next);
        setAnnounce(describe?.(next) ?? "");
      }
      return;
    }
    if (e.key === "Enter" || (e.key === " " && !painting)) {
      e.preventDefault();
      setCursor(start);
      if (painting) {
        painting.onHex(start);
        painting.onEnd();
      } else onHexClick(start, { shift: e.shiftKey });
      return;
    }
    if (e.key === "+" || e.key === "=" || e.key === "-") {
      e.preventDefault();
      const r2 = svgRef.current!.getBoundingClientRect();
      zoomAt(r2.left + r2.width / 2, r2.top + r2.height / 2, e.key === "-" ? 1.25 : 0.8);
    }
  };
  const onKeyUp = (e: React.KeyboardEvent) => {
    if (e.key === " ") spaceHeld.current = false;
  };

  // ---- layers ----------------------------------------------------------------------------

  // Players see revealed hexes plus a ring of fog around them; DMs see the editable grid.
  const fogRing: Axial[] = useMemo(() => {
    if (dmView) return [];
    const fog = new Map<string, Axial>();
    for (const c of cells)
      for (const n of neighbours(c)) if (!cellByKey.has(key(n.q, n.r))) fog.set(key(n.q, n.r), n);
    return [...fog.values()];
  }, [dmView, cells, cellByKey]);

  const detail = exportBox
    ? { labels: true, glyphs: true, grid: true, pictures: true }
    : {
        labels: hexPx >= MIN_PX_LABELS,
        glyphs: hexPx >= MIN_PX_GLYPHS,
        grid: hexPx >= MIN_PX_EMPTY_GRID,
        pictures: hexPx >= MIN_PX_PICTURES,
      };
  const inBox = (a: Axial) => {
    const [x, y] = toPixel(a, SIZE, o);
    const b = range.box;
    return x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h;
  };

  const emptyGrid = useMemo(() => {
    if (!dmView || !detail.grid) return [];
    const out: Axial[] = [];
    for (let row = range.r0; row < range.r1; row++)
      for (let col = range.c0; col < range.c1; col++) {
        const a = offsetToAxial(col, row, o);
        if (!cellByKey.has(key(a.q, a.r))) out.push(a);
      }
    return out;
  }, [dmView, detail.grid, range.r0, range.r1, range.c0, range.c1, o, cellByKey]);

  const visibleCells = useMemo(() => cells.filter(inBox), [cells, range.box]); // eslint-disable-line react-hooks/exhaustive-deps
  const gridArea = useMemo(() => {
    const pts = corners4(map.cols, map.rows, o).map((a) => toPixel(a, SIZE, o));
    if (!pts.length) return null;
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    return { x: Math.min(...xs) - SIZE, y: Math.min(...ys) - SIZE, w: Math.max(...xs) - Math.min(...xs) + SIZE * 2, h: Math.max(...ys) - Math.min(...ys) + SIZE * 2 };
  }, [map.cols, map.rows, o]);

  const coordLabel = useCallback(
    (a: Axial) => {
      const [c, r] = axialToOffset(a, o);
      return `${String(c).padStart(2, "0")}${String(r).padStart(2, "0")}`;
    },
    [o],
  );
  const visibleFog = useMemo(() => fogRing.filter(inBox), [fogRing, range.box]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- picture export ----------------------------------------------------------------------

  const exportDrawn = useRef<(() => void) | null>(null);
  useEffect(() => {
    if (exportBox && exportDrawn.current) {
      const done = exportDrawn.current;
      exportDrawn.current = null;
      done();
    }
  }, [exportBox]);

  useImperativeHandle(controls, () => ({
    async exportImage(format) {
      // Everything placed (DM) or everything known plus its fog edge (players); a blank
      // DM map exports its editable area.
      const hexes = dmView ? (cells.length ? cells : corners4(map.cols, map.rows, o)) : [...cells, ...fogRing];
      if (!hexes.length) throw new Error("Nothing on this map to save yet");
      const pts = hexes.map((a) => toPixel(a, SIZE, o));
      const xs = pts.map((p) => p[0]);
      const ys = pts.map((p) => p[1]);
      const pad = SIZE * 1.5;
      const box = {
        x: Math.min(...xs) - pad,
        y: Math.min(...ys) - pad,
        w: Math.max(...xs) - Math.min(...xs) + pad * 2,
        h: Math.max(...ys) - Math.min(...ys) + pad * 2,
      };
      await new Promise<void>((resolve) => {
        exportDrawn.current = resolve;
        setExportBox(box);
      });
      try {
        const size = fitSize(box.w, box.h, 2);
        const markup = await standaloneSvg(svgRef.current!, box, size, map.name);
        const stem = `${fileStem(map.name)}${dmView ? "-dm" : ""}`;
        if (format === "svg") download(new Blob([markup], { type: "image/svg+xml" }), `${stem}.svg`);
        else download(await svgToPng(markup, size), `${stem}.png`);
      } finally {
        setExportBox(null);
      }
    },
    goTo(a, opts) {
      setCursor(a);
      if (opts?.zoom) {
        const [x, y] = toPixel(a, SIZE, o);
        setView((v) => {
          const w = Math.min(v.w, SIZE * 20);
          const h = (v.h * w) / v.w;
          return { x: x - w / 2, y: y - h / 2, w, h };
        });
      } else centreOn(a);
      setAnnounce(describe?.(a) ?? "");
      svgRef.current?.focus();
    },
  }));

  return (
    <>
      <svg
        ref={svgRef}
        className={`h-full w-full touch-none bg-map-bg select-none ${painting ? "cursor-crosshair" : "cursor-grab"}`}
        viewBox={`${shown.x} ${shown.y} ${shown.w} ${shown.h}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onKeyDown={onKeyDown}
        onKeyUp={onKeyUp}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        tabIndex={0}
        role="application"
        aria-label={`${map.name} hex map. Arrow keys move between hexes, Enter selects${painting ? " or paints" : ""}, plus and minus zoom.`}
        aria-describedby="hexmap-live"
      >
        <defs>
          <clipPath id="hexclip">
            <polygon points={hexPoints} />
          </clipPath>
          <pattern id="fogged" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" style={{ fill: "color-mix(in oklab, var(--th-s50) 35%, transparent)" }} />
            <line x1="0" y1="0" x2="0" y2="8" style={{ stroke: "color-mix(in oklab, var(--th-t900) 35%, transparent)" }} strokeWidth="3" />
          </pattern>
          <MapArtDefs />
        </defs>

        {dmView && !detail.grid && gridArea && (
          <rect {...{ x: gridArea.x, y: gridArea.y, width: gridArea.w, height: gridArea.h }} fill="none" style={{ stroke: GRID }} strokeWidth={4} />
        )}
        <EmptyHexes hexes={dmView ? (exportBox ? [] : emptyGrid) : visibleFog} points={hexPoints} fog={!dmView} o={o} coords={showCoords && dmView && detail.labels} label={coordLabel} />
        <CellLayer
          cells={visibleCells}
          tiles={tiles}
          points={hexPoints}
          rim={rimPoints}
          dmView={dmView}
          o={o}
          labels={detail.labels}
          glyphs={detail.glyphs}
          pictures={detail.pictures}
          coords={showCoords && detail.labels}
          label={coordLabel}
        />
        {closeUps &&
          [...closeUps].map((k) => {
            const [q, r] = k.split(",").map(Number);
            if (!inBox({ q, r })) return null;
            const [x, y] = toPixel({ q, r }, SIZE, o);
            return (
              <g key={`cu-${k}`} transform={`translate(${x + SIZE * 0.42},${y + SIZE * 0.42})`} pointerEvents="none">
                <title>Has a close-up map</title>
                <circle r={9} style={{ fill: "var(--th-s50)", stroke: INK }} strokeWidth={1.2} />
                <use href="#gi-treasure-map" x={-7} y={-7} width={14} height={14} style={{ fill: INK }} />
              </g>
            );
          })}
        {sketches && sketches.length > 0 && <SketchLayer sketches={sketches} o={o} labels={detail.labels} />}
        {draft && draft.points.length > 0 && !exportBox && (
          <SketchLayer sketches={[{ id: "draft", kind: draft.kind, label: "", points: draft.points.map((a) => [a.q, a.r]), status: "draft" }]} o={o} labels={false} drawing />
        )}
        {!exportBox && [...selected].map((k) => {
          const [q, r] = k.split(",").map(Number);
          const [x, y] = toPixel({ q, r }, SIZE, o);
          return <polygon key={k} transform={`translate(${x},${y})`} points={hexPoints} fill="none" style={{ stroke: SELECT }} strokeWidth={4} pointerEvents="none" />;
        })}
        {markers.filter(inBox).map((m) => {
          const [x, y] = toPixel(m, SIZE, o);
          return (
            <g key={m.id} transform={`translate(${x},${y - SIZE * 0.15})`} pointerEvents="none">
              <title>{m.label}</title>
              <MarkerBadge m={m} r={15} ink={INK} hidden={dmView && m.visibility !== "revealed"} hiddenInk={SELECT} />
            </g>
          );
        })}
        {focused && cursor && !exportBox && (
          <polygon
            transform={`translate(${toPixel(cursor, SIZE, o).join(",")})`}
            points={hexPoints}
            fill="none"
            stroke="var(--th-t700)"
            strokeWidth={5}
            strokeDasharray="10 6"
            pointerEvents="none"
          />
        )}
        <Compass box={shown} size={exportBox ? Math.min(exportBox.w, exportBox.h) * 0.08 : 56 / pxPerUnit} />
        {/* Paper grain over everything; oversized so letterboxing never shows an edge. */}
        <rect x={shown.x - shown.w} y={shown.y - shown.h} width={shown.w * 3} height={shown.h * 3} fill="url(#grain)" pointerEvents="none" />
      </svg>
      <div id="hexmap-live" aria-live="polite" className="sr-only">
        {announce}
      </div>
    </>
  );
}

/** The four corners of the editable area, enough to work out its extent without listing every hex. */
function corners4(cols: number, rows: number, o: MapSummary["orientation"]): Axial[] {
  const pts: Axial[] = [];
  for (const c of [0, 1, cols - 2, cols - 1]) for (const r of [0, 1, rows - 2, rows - 1]) if (c >= 0 && r >= 0) pts.push(offsetToAxial(c, r, o));
  return pts;
}

const EmptyHexes = memo(function EmptyHexes(p: {
  hexes: Axial[];
  points: string;
  fog: boolean;
  o: MapSummary["orientation"];
  coords: boolean;
  label: (a: Axial) => string;
}) {
  return (
    <g pointerEvents="none">
      {p.hexes.map((a) => {
        const [x, y] = toPixel(a, SIZE, p.o);
        return (
          <g key={key(a.q, a.r)} transform={`translate(${x},${y})`}>
            <polygon points={p.points} style={{ fill: p.fog ? FOG : "transparent", stroke: p.fog ? FOG_EDGE : GRID }} strokeWidth={1} />
            {p.fog && <polygon points={p.points} fill="url(#fog-hatch)" />}
            {p.coords && (
              <text y={SIZE * 0.62} textAnchor="middle" fontSize={9} style={{ fill: "var(--th-t500)" }}>
                {p.label(a)}
              </text>
            )}
          </g>
        );
      })}
    </g>
  );
});

const CellLayer = memo(function CellLayer(p: {
  cells: Cell[];
  tiles: Map<string, Tile>;
  points: string;
  rim: string;
  dmView: boolean;
  o: MapSummary["orientation"];
  labels: boolean;
  glyphs: boolean;
  pictures: boolean;
  coords: boolean;
  label: (a: Axial) => string;
}) {
  return (
    <g pointerEvents="none">
      {p.cells.map((c) => {
        // Painted tiles are pointy-top; a flat-top map zooms them in until they cover the hex.
        const imgHalf = (SIZE / TILE_IMAGE_HEX) * (p.o === "flat" ? 2 / Math.sqrt(3) : 1) * 1.02;
        const [x, y] = toPixel(c, SIZE, p.o);
        const t = c.tile_id ? p.tiles.get(c.tile_id) : undefined;
        const dmOnly = p.dmView && c.visibility === "dm_only";
        const art = t && !t.image_id ? terrainArt(t) : null;
        return (
          <g key={`${c.q},${c.r}`} transform={`translate(${x},${y})`}>
            {/* Tiles with drawn features keep their ground upright (painted light stays
                consistent) and turn only the features. */}
            <g transform={art?.features ? undefined : `rotate(${c.rotation * 60})`}>
              <polygon points={p.points} style={{ fill: terrainFill(t?.color ?? "#cccccc") }} />
              {art?.hatch && p.glyphs && <polygon points={p.points} fill={`url(#hatch-${art.hatch})`} />}
              {t?.image_id && p.pictures && (
                <image
                  href={mediaUrl(t.image_id)}
                  x={-SIZE}
                  y={-SIZE}
                  width={SIZE * 2}
                  height={SIZE * 2}
                  clipPath="url(#hexclip)"
                  preserveAspectRatio="xMidYMid slice"
                />
              )}
              {art?.image && p.pictures && (
                <image
                  href={art.image}
                  x={-imgHalf}
                  y={-imgHalf}
                  width={imgHalf * 2}
                  height={imgHalf * 2}
                  clipPath="url(#hexclip)"
                />
              )}
              {art?.features && (
                <g clipPath="url(#hexclip)">
                  <g transform={`rotate(${c.rotation * 60})`}>
                    <TileFeaturesSvg f={art.features} size={SIZE} o={p.o} />
                  </g>
                </g>
              )}
            </g>
            {art?.icon &&
              p.glyphs &&
              ICON_SPOTS[art.count].map(([dx, dy, scale], i) => (
                <use
                  key={i}
                  href={`#gi-${art.icon}`}
                  x={dx - (SIZE * scale) / 2}
                  y={dy - (SIZE * scale) / 2}
                  width={SIZE * scale}
                  height={SIZE * scale}
                  style={{ fill: INK }}
                  opacity={0.88}
                />
              ))}
            {t?.glyph && !t.image_id && !art?.icon && !art?.image && p.glyphs && (
              <text textAnchor="middle" dominantBaseline="central" fontSize={SIZE * 0.6} style={{ fill: INK }} opacity={0.7}>
                {t.glyph}
              </text>
            )}
            {!t?.image_id && !art?.image && p.glyphs && <polygon points={p.rim} fill="none" stroke={RIM} strokeWidth={5} />}
            {p.dmView && c.visibility === "unknown" && <polygon points={p.points} fill="url(#fogged)" />}
            <polygon
              points={p.points}
              fill="none"
              style={{ stroke: dmOnly ? SELECT : EDGE }}
              strokeWidth={dmOnly ? 3 : 1.2}
              strokeDasharray={dmOnly ? "6 4" : undefined}
            />
            {c.label && p.labels && (
              <text
                y={SIZE * 0.55}
                textAnchor="middle"
                fontSize={11}
                style={{ fill: INK, stroke: HALO }}
                strokeWidth={3}
                strokeLinejoin="round"
                paintOrder="stroke"
                className="font-display"
              >
                {c.label}
              </text>
            )}
            {p.coords && (
              <text
                y={-SIZE * 0.55}
                textAnchor="middle"
                fontSize={9}
                style={{ fill: "var(--th-t700)", stroke: HALO }}
                strokeWidth={2.5}
                paintOrder="stroke"
              >
                {p.label(c)}
              </text>
            )}
          </g>
        );
      })}
    </g>
  );
});

// Player cartography is drawn in the accent ink with a dashed, hand-drawn line, so it never
// reads as DM-confirmed terrain. Pending sketches are fainter; sent-back ones use the danger ink.
const PLAYER_INK = "var(--th-a700)";
const SKETCH_HALO = "color-mix(in oklab, var(--th-s50) 80%, transparent)";

type SketchLike = Pick<Sketch, "id" | "kind" | "label" | "points" | "status">;

const SketchLayer = memo(function SketchLayer(p: { sketches: SketchLike[]; o: MapSummary["orientation"]; labels: boolean; drawing?: boolean }) {
  return (
    <g pointerEvents="none">
      {p.sketches.map((s) => {
        const ink = p.drawing || s.status === "rejected" ? "var(--th-d600)" : PLAYER_INK;
        const faint = s.status === "submitted" || (s.status === "draft" && !p.drawing);
        const opacity = faint ? 0.6 : 1;
        const px = s.points.map(([q, r]) => toPixel({ q, r }, SIZE, p.o));
        if (s.kind === "site") {
          const [x, y] = px[0];
          return (
            <g key={s.id} transform={`translate(${x},${y})`} opacity={opacity}>
              <title>{s.label}</title>
              <circle r={SIZE * 0.66} fill="none" style={{ stroke: SKETCH_HALO }} strokeWidth={6} />
              <circle r={SIZE * 0.66} fill="none" style={{ stroke: ink }} strokeWidth={2.5} strokeDasharray="7 5" strokeLinecap="round" />
              <g transform={`translate(${SIZE * 0.47},${-SIZE * 0.47})`}>
                <circle r={9} style={{ fill: "var(--th-s50)", stroke: ink }} strokeWidth={1.5} />
                <text textAnchor="middle" dominantBaseline="central" fontSize={13} fontWeight={700} style={{ fill: ink }}>
                  ?
                </text>
              </g>
              {p.labels && s.label && (
                <text y={SIZE * 0.86} textAnchor="middle" fontSize={10} fontStyle="italic" style={{ fill: ink, stroke: SKETCH_HALO }} strokeWidth={3} paintOrder="stroke" className="font-display">
                  {s.label}?
                </text>
              )}
            </g>
          );
        }
        const runs = routeRuns(s.points);
        const longest = runs.reduce((a, b) => (b.length > a.length ? b : a), runs[0]);
        const mid = longest[Math.floor((longest.length - 1) / 2)];
        const next = longest[Math.floor((longest.length - 1) / 2) + 1];
        const [mx, my] = toPixel({ q: mid[0], r: mid[1] }, SIZE, p.o);
        const [nx, ny] = next ? toPixel({ q: next[0], r: next[1] }, SIZE, p.o) : [mx, my];
        return (
          <g key={s.id} opacity={opacity}>
            <title>{s.label}</title>
            {runs.map((run, i) => {
              const pts = run.map(([q, r]) => toPixel({ q, r }, SIZE, p.o).join(",")).join(" ");
              return (
                <g key={i}>
                  <polyline points={pts} fill="none" style={{ stroke: SKETCH_HALO }} strokeWidth={8} strokeLinecap="round" strokeLinejoin="round" />
                  <polyline points={pts} fill="none" style={{ stroke: ink }} strokeWidth={3.5} strokeDasharray={faint ? "3 7" : "12 7"} strokeLinecap="round" strokeLinejoin="round" />
                </g>
              );
            })}
            {p.drawing &&
              px.map(([x, y], i) => <circle key={i} cx={x} cy={y} r={i === px.length - 1 ? 6 : 4} style={{ fill: ink, stroke: "var(--th-s50)" }} strokeWidth={1.5} />)}
            {p.labels && s.label && (
              <text
                x={(mx + nx) / 2}
                y={(my + ny) / 2 - 8}
                textAnchor="middle"
                fontSize={11}
                fontStyle="italic"
                style={{ fill: ink, stroke: SKETCH_HALO }}
                strokeWidth={3}
                paintOrder="stroke"
                className="font-display"
              >
                {s.label}
              </text>
            )}
          </g>
        );
      })}
    </g>
  );
});

/** A compass rose in the bottom-right corner, north up. Kept the same size on screen; saved
 *  pictures get one sized to the map. */
function Compass({ box, size }: { box: View; size: number }) {
  if (!Number.isFinite(size) || size <= 0) return null;
  const x = box.x + box.w - size * 0.75;
  const y = box.y + box.h - size * 0.85;
  return (
    <g transform={`translate(${x},${y})`} pointerEvents="none" aria-hidden opacity={0.85}>
      <circle r={size * 0.52} style={{ fill: HALO, stroke: INK }} strokeWidth={size * 0.02} />
      <use href="#gi-compass" x={-size * 0.42} y={-size * 0.42} width={size * 0.84} height={size * 0.84} style={{ fill: INK }} />
      <text y={-size * 0.6} textAnchor="middle" fontSize={size * 0.26} className="font-display" style={{ fill: INK, stroke: HALO }} strokeWidth={size * 0.05} paintOrder="stroke">
        N
      </text>
    </g>
  );
}
