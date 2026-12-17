import type { Orientation } from "../lib/hex";
import type { Edge, TileFeatures } from "./terrain";
import { terrainFill } from "./MapArt";

// Rivers, roads, coasts and chasms drawn from edge to edge of a hex. Each one leaves a hex
// at the middle of an edge, so it lines up with the same feature in the hex next door.
// Drawn in the hex's own frame: the caller rotates the group by the cell's rotation.

const INK = "var(--th-t900)";
// Water is stronger than the washed terrain fills so it reads against painted ground too.
const WATER = "color-mix(in oklab, #4f8fc4 80%, var(--th-map-bg))";
const SEA = "color-mix(in oklab, #2c628f 85%, var(--th-map-bg))";
const DIRT = terrainFill("#a8875f");
const STONE = terrainFill("#a29c92");
const CHASM = terrainFill("#4a3a2e");

const rad = (deg: number) => (deg * Math.PI) / 180;
/** Angle of an edge's midpoint, in degrees (SVG: clockwise from east). */
export const edgeAngle = (e: number, o: Orientation) => (o === "pointy" ? 0 : 30) + 60 * e;
const at = (deg: number, r: number) => [r * Math.cos(rad(deg)), r * Math.sin(rad(deg))] as const;
const pt = ([x, y]: readonly [number, number]) => `${x.toFixed(2)} ${y.toFixed(2)}`;

/** One path joining the given edges: a line for one, a curve for two, spokes for more. */
export function edgePath(edges: Edge[], size: number, o: Orientation): string {
  const r = (size * Math.sqrt(3)) / 2;
  const mids = edges.map((e) => at(edgeAngle(e, o), r));
  if (mids.length === 2) return `M${pt(mids[0])}Q0 0 ${pt(mids[1])}`;
  return mids.map((m) => `M${pt(m)}L0 0`).join("");
}

/** Water on the given adjacent sides, bounded by a shoreline that bows towards the land. */
export function seaPath(edges: Edge[], size: number, o: Orientation): string {
  const angles = edges.map((e) => edgeAngle(e, o));
  const corners = [at(angles[0] - 30, size), ...angles.map((a) => at(a + 30, size))];
  // Pull the shoreline away from the water so a single sea edge still shows a strip.
  const mean = angles.reduce((s, a) => s + a, 0) / angles.length;
  const ctrl = at(mean + 180, size * (edges.length >= 3 ? 0.15 : -0.35));
  return `M${corners.map(pt).join("L")}Q${pt(ctrl)} ${pt(corners[0])}Z`;
}

export function TileFeaturesSvg({ f, size, o }: { f: TileFeatures; size: number; o: Orientation }) {
  const river = size * 0.2;
  const road = size * (f.roadStyle === "trail" ? 0.08 : 0.16);
  const chasm = size * (f.chasmWidth === "narrow" ? 0.2 : 0.42);
  const roadAngle = f.road ? edgeAngle(f.road[0], o) : 0;
  const riverAngle = f.river ? edgeAngle(f.river[0], o) : 0;
  const line = { fill: "none", strokeLinecap: "round", strokeLinejoin: "round" } as const;
  return (
    <g pointerEvents="none">
      {f.sea && (
        <>
          <path d={seaPath(f.sea, size, o)} style={{ fill: SEA }} />
          <path d={seaPath(f.sea, size, o)} fill="url(#hatch-waves)" />
        </>
      )}
      {f.chasm && (
        <>
          <path d={edgePath(f.chasm, size, o)} {...line} style={{ stroke: INK }} strokeWidth={chasm + 3} opacity={0.7} strokeLinecap="butt" />
          <path d={edgePath(f.chasm, size, o)} {...line} style={{ stroke: CHASM }} strokeWidth={chasm} strokeLinecap="butt" />
          <path d={edgePath(f.chasm, size, o)} {...line} style={{ stroke: INK }} strokeWidth={chasm * 0.45} opacity={0.45} strokeLinecap="butt" />
        </>
      )}
      {f.cliff && (
        <>
          <path d={edgePath(f.cliff, size, o)} {...line} style={{ stroke: INK }} strokeWidth={size * 0.16} strokeDasharray="1.2 2.8" strokeLinecap="butt" opacity={0.75} />
          <path d={edgePath(f.cliff, size, o)} {...line} style={{ stroke: INK }} strokeWidth={1.6} />
        </>
      )}
      {f.mark === "estuary" && f.sea && (
        <path
          d={`M${pt(at(riverAngle + 180 - 24, size * 0.88))}L${pt(at(riverAngle, river * 0.4))}L${pt(at(riverAngle + 180 + 24, size * 0.88))}Z`}
          style={{ fill: WATER }}
        />
      )}
      {f.river && (
        <>
          <path d={edgePath(f.river, size, o)} {...line} style={{ stroke: INK }} strokeWidth={river + 2.5} opacity={0.55} strokeLinecap="butt" />
          <path d={edgePath(f.river, size, o)} {...line} style={{ stroke: WATER }} strokeWidth={river} strokeLinecap={f.river.length === 1 ? "round" : "butt"} />
        </>
      )}
      {f.mark === "delta" && f.river && (
        <path
          d={[-28, 0, 28].map((d) => `M0 0Q${pt(at(riverAngle + 180 + d / 2, size * 0.3))} ${pt(at(riverAngle + 180 + d, size * 0.7))}`).join("")}
          {...line}
          style={{ stroke: WATER }}
          strokeWidth={river * 0.55}
        />
      )}
      {f.pool && (
        <circle r={size * (f.pool === "large" ? 0.58 : 0.26)} style={{ fill: WATER, stroke: INK }} strokeWidth={1.5} strokeOpacity={0.6} />
      )}
      {f.pool && <circle r={size * (f.pool === "large" ? 0.58 : 0.26)} fill="url(#hatch-waves)" />}
      {f.road && f.mark !== "ford" && (
        <Road d={edgePath(f.road, size, o)} width={road} style={f.roadStyle ?? "dirt"} line={line} />
      )}
      {f.road && f.mark === "ford" && (
        <g opacity={0.75}>
          <Road d={edgePath(f.road, size, o)} width={road} style="dirt" line={line} />
        </g>
      )}
      {f.mark === "ford" &&
        [-1, 0, 1].map((i) => (
          <circle key={i} cx={at(roadAngle, i * river * 0.5)[0]} cy={at(roadAngle, i * river * 0.5)[1]} r={road * 0.28} style={{ fill: STONE, stroke: INK }} strokeWidth={0.8} />
        ))}
      {(f.mark === "bridge-stone" || f.mark === "bridge-wood") && (
        <g transform={`rotate(${roadAngle})`}>
          <rect x={-river * 1.5} y={-road * 0.85} width={river * 3} height={road * 1.7} rx={f.mark === "bridge-stone" ? road * 0.4 : 0} style={{ fill: f.mark === "bridge-stone" ? STONE : DIRT, stroke: INK }} strokeWidth={1.3} />
          {f.mark === "bridge-wood" &&
            [-2, -1, 0, 1, 2].map((i) => <line key={i} x1={i * river * 0.5} x2={i * river * 0.5} y1={-road * 0.85} y2={road * 0.85} style={{ stroke: INK }} strokeWidth={0.7} />)}
        </g>
      )}
      {f.mark === "ferry" && (
        <g transform={`rotate(${riverAngle})`}>
          <rect x={-road * 0.9} y={-river * 0.32} width={road * 1.8} height={river * 0.64} rx={1} style={{ fill: DIRT, stroke: INK }} strokeWidth={1} />
        </g>
      )}
      {(f.mark === "falls" || f.mark === "rapids") && (
        <g transform={`rotate(${riverAngle})`} style={{ stroke: INK }} fill="none" strokeWidth={1.1} strokeLinecap="round">
          {f.mark === "falls" ? (
            <>
              <line x1={0} x2={0} y1={-river * 0.9} y2={river * 0.9} strokeWidth={3} />
              {[-0.35, 0, 0.35].map((y) => (
                <path key={y} d={`M${river * 0.35} ${y * river}l${river * 1.1} 0`} strokeWidth={1.4} opacity={0.75} />
              ))}
              {[-0.3, 0.3].map((y) => (
                <circle key={y} cx={river * 0.7} cy={y * river * 1.6} r={river * 0.18} style={{ fill: "var(--th-map-bg)" }} />
              ))}
            </>
          ) : (
            [-0.5, 0, 0.5].map((x) => <path key={x} d={`M${(x - 0.12) * size} ${-river * 0.3}l${river * 0.3} ${river * 0.3}l${-river * 0.3} ${river * 0.3}`} />)
          )}
        </g>
      )}
      {f.mark === "spring" && (
        <circle r={river * 0.85} style={{ fill: WATER, stroke: INK }} strokeWidth={1.4} />
      )}
    </g>
  );
}

function Road(p: { d: string; width: number; style: "dirt" | "stone" | "trail"; line: Record<string, string> }) {
  if (p.style === "trail")
    return <path d={p.d} {...p.line} style={{ stroke: INK }} strokeWidth={p.width} strokeDasharray={`${p.width * 1.6} ${p.width * 1.4}`} opacity={0.8} />;
  return (
    <>
      <path d={p.d} {...p.line} style={{ stroke: INK }} strokeWidth={p.width + 2.2} opacity={0.6} strokeLinecap="butt" />
      <path d={p.d} {...p.line} style={{ stroke: p.style === "stone" ? STONE : DIRT }} strokeWidth={p.width} strokeLinecap="butt" />
      {p.style === "stone" && <path d={p.d} {...p.line} style={{ stroke: INK }} strokeWidth={0.8} strokeDasharray="3 3" opacity={0.6} />}
    </>
  );
}
