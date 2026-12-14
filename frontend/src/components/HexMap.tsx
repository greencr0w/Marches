import { useEffect, useMemo, useRef, useState } from "react";
import { mediaUrl } from "../lib/api";
import { type Axial, axialToOffset, corners, gridCells, key, neighbours, toPixel } from "../lib/hex";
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

interface Props {
  map: MapSummary;
  cells: Cell[];
  markers: Marker[];
  tiles: Map<string, Tile>;
  dmView: boolean;
  selected: Set<string>;
  showCoords: boolean;
  onHexClick: (a: Axial, ev: { shift: boolean }) => void;
}

interface View {
  x: number;
  y: number;
  w: number;
  h: number;
}

export default function HexMap({ map, cells, markers, tiles, dmView, selected, showCoords, onHexClick }: Props) {
  const o = map.orientation;
  const hexPoints = useMemo(() => corners(SIZE, o).map((p) => p.join(",")).join(" "), [o]);
  const cellByKey = useMemo(() => new Map(cells.map((c) => [key(c.q, c.r), c])), [cells]);

  // Players see revealed hexes plus a ring of fog around them; DMs see the whole editable grid.
  const background: Axial[] = useMemo(() => {
    if (dmView) return gridCells(map.cols, map.rows, o).filter((a) => !cellByKey.has(key(a.q, a.r)));
    const fog = new Map<string, Axial>();
    for (const c of cells)
      for (const n of neighbours(c))
        if (!cellByKey.has(key(n.q, n.r))) fog.set(key(n.q, n.r), n);
    return [...fog.values()];
  }, [dmView, map.cols, map.rows, o, cells, cellByKey]);

  // Fit the content on first load / when the map changes.
  const bounds = useMemo(() => {
    const pts = (dmView || cells.length === 0 ? gridCells(map.cols, map.rows, o) : [...cells, ...background]).map(
      (a) => toPixel(a, SIZE, o),
    );
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const pad = SIZE * 2;
    return { x: Math.min(...xs) - pad, y: Math.min(...ys) - pad, w: Math.max(...xs) - Math.min(...xs) + pad * 2, h: Math.max(...ys) - Math.min(...ys) + pad * 2 };
  }, [map.id, dmView, cells.length === 0]);

  const [view, setView] = useState<View>(bounds);
  useEffect(() => setView(bounds), [bounds]);

  const svgRef = useRef<SVGSVGElement>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const dragged = useRef(0);
  const pinch = useRef<number | null>(null);

  const toSvg = (clientX: number, clientY: number, v = view) => {
    const r = svgRef.current!.getBoundingClientRect();
    const scale = Math.max(v.w / r.width, v.h / r.height);
    const ox = v.x + (v.w - r.width * scale) / 2;
    const oy = v.y + (v.h - r.height * scale) / 2;
    return { x: ox + (clientX - r.left) * scale, y: oy + (clientY - r.top) * scale, scale };
  };

  const zoomAt = (clientX: number, clientY: number, factor: number) =>
    setView((v) => {
      const p = toSvg(clientX, clientY, v);
      const w = Math.min(Math.max(v.w * factor, SIZE * 6), bounds.w * 4);
      const f = w / v.w;
      return { x: p.x - (p.x - v.x) * f, y: p.y - (p.y - v.y) * f, w, h: v.h * f };
    });

  useEffect(() => {
    const el = svgRef.current!;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomAt(e.clientX, e.clientY, Math.exp(e.deltaY * 0.0015));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });

  const onPointerDown = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    dragged.current = 0;
    pinch.current = null;
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const prev = pointers.current.get(e.pointerId);
    if (!prev) return;
    // Capture only once the pointer actually drags, so a plain tap still clicks the hex under it.
    if (dragged.current > 4 && !svgRef.current!.hasPointerCapture(e.pointerId))
      svgRef.current!.setPointerCapture(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch.current) zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, pinch.current / d);
      pinch.current = d;
      dragged.current += 10;
      return;
    }
    const dx = e.clientX - prev.x;
    const dy = e.clientY - prev.y;
    dragged.current += Math.abs(dx) + Math.abs(dy);
    const { scale } = toSvg(e.clientX, e.clientY);
    setView((v) => ({ ...v, x: v.x - dx * scale, y: v.y - dy * scale }));
  };
  const onPointerUp = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
  };

  const click = (a: Axial) => (e: React.MouseEvent) => {
    if (dragged.current > 6) return;
    onHexClick(a, { shift: e.shiftKey || e.metaKey || e.ctrlKey });
  };

  const coordLabel = (a: Axial) => {
    const [c, r] = axialToOffset(a, o);
    return `${String(c).padStart(2, "0")}${String(r).padStart(2, "0")}`;
  };

  return (
    <svg
      ref={svgRef}
      className="h-full w-full touch-none select-none bg-map-bg"
      viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      role="application"
      aria-label={`${map.name} hex map`}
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

      {background.map((a) => {
        const [x, y] = toPixel(a, SIZE, o);
        return (
          <g key={key(a.q, a.r)} transform={`translate(${x},${y})`} onClick={click(a)} className="cursor-pointer">
            <polygon
              points={hexPoints}
              style={{ fill: dmView ? "transparent" : FOG, stroke: dmView ? GRID : FOG_EDGE }}
              strokeWidth={1}
            />
            {selected.has(key(a.q, a.r)) && <polygon points={hexPoints} fill="none" style={{ stroke: SELECT }} strokeWidth={4} />}
            {showCoords && dmView && (
              <text y={SIZE * 0.62} textAnchor="middle" fontSize={9} style={{ fill: "var(--th-t500)" }}>
                {coordLabel(a)}
              </text>
            )}
          </g>
        );
      })}

      {cells.map((c) => {
        const [x, y] = toPixel(c, SIZE, o);
        const t = c.tile_id ? tiles.get(c.tile_id) : undefined;
        const k = key(c.q, c.r);
        return (
          <g key={c.id} transform={`translate(${x},${y})`} onClick={click(c)} className="cursor-pointer">
            <g transform={`rotate(${c.rotation * 60})`}>
              <polygon points={hexPoints} fill={t?.color ?? "#ddd"} />
              {t?.image_id && (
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
              {t?.glyph && !t.image_id && (
                <text textAnchor="middle" dominantBaseline="central" fontSize={SIZE * 0.6} fill="rgba(43,34,25,0.55)">
                  {t.glyph}
                </text>
              )}
            </g>
            {dmView && c.visibility === "unknown" && <polygon points={hexPoints} fill="url(#fogged)" />}
            <polygon
              points={hexPoints}
              fill="none"
              stroke={dmView && c.visibility === "dm_only" ? "#9b3b2f" : "rgba(43,34,25,0.35)"}
              strokeWidth={dmView && c.visibility === "dm_only" ? 3 : 1}
              strokeDasharray={dmView && c.visibility === "dm_only" ? "6 4" : undefined}
            />
            {c.label && (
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
            {showCoords && (
              <text
                y={-SIZE * 0.55}
                textAnchor="middle"
                fontSize={9}
                fill="rgba(43,34,25,0.75)"
                stroke="rgba(251,247,238,0.6)"
                strokeWidth={2.5}
                paintOrder="stroke"
              >
                {coordLabel(c)}
              </text>
            )}
            {selected.has(k) && <polygon points={hexPoints} fill="none" style={{ stroke: SELECT }} strokeWidth={4} />}
          </g>
        );
      })}

      {markers.map((m) => {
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
    </svg>
  );
}
