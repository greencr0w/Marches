import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { mediaUrl } from "../lib/api";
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
  toPixel,
  visibleRange,
} from "../lib/hex";
import type { Cell, MapSummary, Marker, Tile } from "../lib/types";

const SIZE = 40; // hex radius in SVG units
// Map chrome follows the active theme; tile art, tile colours and anything drawn on a
// tile stay theme-independent so maps look the same to everyone.
const FOG = "var(--th-fog)";
const GRID = "color-mix(in oklab, var(--th-t700) 22%, transparent)";
const FOG_EDGE = "color-mix(in oklab, var(--th-t700) 30%, transparent)";
const SELECT = "var(--th-d600)";
const LABEL_HALO = "rgba(251,247,238,0.85)";
const MARKER_ICON: Record<Marker["kind"], string> = { settlement: "⌂", dungeon: "☗", landmark: "◆", poi: "●" };
// Below these on-screen hex sizes (px) we skip detail nobody could read anyway.
const MIN_PX_LABELS = 26;
const MIN_PX_GLYPHS = 12;
const MIN_PX_EMPTY_GRID = 7;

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
}

interface View {
  x: number;
  y: number;
  w: number;
  h: number;
}

export default function HexMap(props: Props) {
  const { map, cells, markers, tiles, dmView, selected, showCoords, onHexClick, painting, describe } = props;
  const o = map.orientation;
  const hexPoints = useMemo(() => corners(SIZE, o).map((p) => p.join(",")).join(" "), [o]);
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
    const v = { x: snap(view.x) - step, y: snap(view.y) - step, w: view.w + step * 3, h: view.h + step * 3 };
    return { ...visibleRange(v, SIZE, o, map.cols, map.rows), box: v };
  }, [view.x, view.y, view.w, view.h, o, map.cols, map.rows]);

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

  const detail = { labels: hexPx >= MIN_PX_LABELS, glyphs: hexPx >= MIN_PX_GLYPHS, grid: hexPx >= MIN_PX_EMPTY_GRID };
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

  return (
    <>
      <svg
        ref={svgRef}
        className={`h-full w-full touch-none bg-map-bg select-none ${painting ? "cursor-crosshair" : "cursor-grab"}`}
        viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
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
            <rect width="8" height="8" fill="rgba(240,234,220,0.35)" />
            <line x1="0" y1="0" x2="0" y2="8" stroke="rgba(60,50,40,0.35)" strokeWidth="3" />
          </pattern>
        </defs>

        {dmView && !detail.grid && gridArea && (
          <rect {...{ x: gridArea.x, y: gridArea.y, width: gridArea.w, height: gridArea.h }} fill="none" style={{ stroke: GRID }} strokeWidth={4} />
        )}
        <EmptyHexes hexes={dmView ? emptyGrid : visibleFog} points={hexPoints} fog={!dmView} o={o} coords={showCoords && dmView && detail.labels} label={coordLabel} />
        <CellLayer
          cells={visibleCells}
          tiles={tiles}
          points={hexPoints}
          dmView={dmView}
          o={o}
          labels={detail.labels}
          glyphs={detail.glyphs}
          coords={showCoords && detail.labels}
          label={coordLabel}
        />
        {[...selected].map((k) => {
          const [q, r] = k.split(",").map(Number);
          const [x, y] = toPixel({ q, r }, SIZE, o);
          return <polygon key={k} transform={`translate(${x},${y})`} points={hexPoints} fill="none" style={{ stroke: SELECT }} strokeWidth={4} pointerEvents="none" />;
        })}
        {markers.filter(inBox).map((m) => {
          const [x, y] = toPixel(m, SIZE, o);
          return (
            <g key={m.id} transform={`translate(${x},${y - SIZE * 0.15})`} pointerEvents="none">
              <circle r={9} fill="#fbf7ee" stroke={m.visibility === "revealed" ? "#2b2219" : "#9b3b2f"} strokeWidth={1.5} />
              <text textAnchor="middle" dominantBaseline="central" fontSize={11}>
                {MARKER_ICON[m.kind]}
              </text>
            </g>
          );
        })}
        {focused && cursor && (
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
  dmView: boolean;
  o: MapSummary["orientation"];
  labels: boolean;
  glyphs: boolean;
  coords: boolean;
  label: (a: Axial) => string;
}) {
  return (
    <g pointerEvents="none">
      {p.cells.map((c) => {
        const [x, y] = toPixel(c, SIZE, p.o);
        const t = c.tile_id ? p.tiles.get(c.tile_id) : undefined;
        const dmOnly = p.dmView && c.visibility === "dm_only";
        return (
          <g key={`${c.q},${c.r}`} transform={`translate(${x},${y})`}>
            <g transform={`rotate(${c.rotation * 60})`}>
              <polygon points={p.points} fill={t?.color ?? "#ddd"} />
              {t?.image_id && p.glyphs && (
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
              {t?.glyph && !t.image_id && p.glyphs && (
                <text textAnchor="middle" dominantBaseline="central" fontSize={SIZE * 0.6} fill="rgba(43,34,25,0.55)">
                  {t.glyph}
                </text>
              )}
            </g>
            {p.dmView && c.visibility === "unknown" && <polygon points={p.points} fill="url(#fogged)" />}
            <polygon
              points={p.points}
              fill="none"
              stroke={dmOnly ? "#9b3b2f" : "rgba(43,34,25,0.35)"}
              strokeWidth={dmOnly ? 3 : 1}
              strokeDasharray={dmOnly ? "6 4" : undefined}
            />
            {c.label && p.labels && (
              <text
                y={SIZE * 0.55}
                textAnchor="middle"
                fontSize={10}
                fontWeight={600}
                fill="#2b2219"
                stroke={LABEL_HALO}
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
                fill="rgba(43,34,25,0.75)"
                stroke="rgba(251,247,238,0.6)"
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
