import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MapArtDefs } from "../art/MapArt";
import { MARKER_ART } from "../art/terrain";
import { mediaUrl } from "../lib/api";
import type { MapSummary, Marker } from "../lib/types";

// A picture map: an uploaded regional map, city plan or dungeon, with pins on it.
// Pins sit at fractions of the picture's size, so replacing the picture with a bigger
// scan keeps them in place. Pan by dragging, zoom with the wheel, pinch or + and -.

interface Props {
  map: MapSummary;
  markers: Marker[];
  selected: string | null;
  onPin: (id: string) => void;
  /** Set while the DM is placing a pin: a click anywhere puts it there. */
  onPlace?: (x: number, y: number) => void;
}

const PIN = 16;

export default function PictureMap({ map, markers, selected, onPin, onPlace }: Props) {
  const W = map.image_width ?? 1000;
  const H = map.image_height ?? 1000;
  const home = useMemo(() => ({ x: -W * 0.05, y: -H * 0.05, w: W * 1.1, h: H * 1.1 }), [W, H]);
  const [view, setView] = useState(home);
  useEffect(() => setView(home), [home, map.id]);
  const svgRef = useRef<SVGSVGElement>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const dragged = useRef(0);
  const pinch = useRef<number | null>(null);

  const toSvg = useCallback((cx: number, cy: number, v = view) => {
    const r = svgRef.current!.getBoundingClientRect();
    const scale = Math.max(v.w / r.width, v.h / r.height);
    return { x: v.x + (v.w - r.width * scale) / 2 + (cx - r.left) * scale, y: v.y + (v.h - r.height * scale) / 2 + (cy - r.top) * scale, scale };
  }, [view]);

  const zoomAt = useCallback(
    (cx: number, cy: number, factor: number) =>
      setView((v) => {
        const p = toSvg(cx, cy, v);
        const w = Math.min(Math.max(v.w * factor, Math.max(W, H) / 40), Math.max(W, H) * 3);
        const f = w / v.w;
        return { x: p.x - (p.x - v.x) * f, y: p.y - (p.y - v.y) * f, w, h: v.h * f };
      }),
    [toSvg, W, H],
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

  // Pins keep the same size on screen whatever the zoom.
  const [pxPerUnit, setPxPerUnit] = useState(1);
  useEffect(() => {
    const r = svgRef.current?.getBoundingClientRect();
    if (r?.width) setPxPerUnit(Math.min(r.width / view.w, r.height / view.h));
  }, [view.w, view.h]);
  const s = 1 / pxPerUnit;

  const onPointerDown = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    dragged.current = 0;
    pinch.current = null;
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const prev = pointers.current.get(e.pointerId);
    if (!prev) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (dragged.current > 4 && !svgRef.current!.hasPointerCapture(e.pointerId)) svgRef.current!.setPointerCapture(e.pointerId);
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
    const wasDown = pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    if (!wasDown || e.type !== "pointerup" || dragged.current > 6 || pointers.current.size) return;
    const p = toSvg(e.clientX, e.clientY);
    // The nearest pin within reach, else a new pin if placing.
    let best: { id: string; d: number } | null = null;
    for (const m of markers) {
      const d = Math.hypot((m.x ?? 0) * W - p.x, (m.y ?? 0) * H - p.y) / p.scale;
      if (d < PIN * 1.4 && (!best || d < best.d)) best = { id: m.id, d };
    }
    if (best && !onPlace) onPin(best.id);
    else if (onPlace && p.x >= 0 && p.y >= 0 && p.x <= W && p.y <= H) onPlace(p.x / W, p.y / H);
    else if (best) onPin(best.id);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "+" || e.key === "=" || e.key === "-") {
      e.preventDefault();
      const r = svgRef.current!.getBoundingClientRect();
      zoomAt(r.left + r.width / 2, r.top + r.height / 2, e.key === "-" ? 1.25 : 0.8);
    }
  };

  return (
    <svg
      ref={svgRef}
      className={`h-full w-full touch-none bg-map-bg select-none ${onPlace ? "cursor-crosshair" : "cursor-grab"}`}
      viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onKeyDown={onKeyDown}
      tabIndex={0}
      role="application"
      aria-label={`${map.name}, picture map with ${markers.length} pin${markers.length === 1 ? "" : "s"}. Plus and minus zoom; the pins are also listed beside the map.`}
    >
      <defs>
        <MapArtDefs />
      </defs>
      {map.image_id && <image href={mediaUrl(map.image_id)} width={W} height={H} preserveAspectRatio="none" />}
      <rect width={W} height={H} fill="none" style={{ stroke: "color-mix(in oklab, var(--th-t900) 45%, transparent)" }} strokeWidth={2 * s} />
      {markers.map((m) => {
        const hidden = m.visibility !== "revealed";
        const ring = hidden ? "var(--th-d600)" : m.kind === "party" ? "var(--th-a700)" : "var(--th-t900)";
        return (
          <g key={m.id} transform={`translate(${(m.x ?? 0) * W},${(m.y ?? 0) * H}) scale(${s})`} pointerEvents="none">
            <title>{m.label}</title>
            {selected === m.id && <circle r={PIN + 6} fill="none" style={{ stroke: "var(--th-d600)" }} strokeWidth={3} strokeDasharray="6 4" />}
            <circle r={PIN} style={{ fill: "var(--th-s50)", stroke: ring }} strokeWidth={m.kind === "party" ? 3 : 2} strokeDasharray={hidden ? "5 3" : undefined} />
            <use href={`#gi-${MARKER_ART[m.kind]}`} x={-11} y={-11} width={22} height={22} style={{ fill: ring }} />
            <text
              y={PIN + 14}
              textAnchor="middle"
              fontSize={13}
              className="font-display"
              style={{ fill: "var(--th-t900)", stroke: "color-mix(in oklab, var(--th-s50) 85%, transparent)" }}
              strokeWidth={3}
              paintOrder="stroke"
            >
              {m.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
