import { markerLook } from "../art/markers";
import type { Marker } from "../lib/types";

/** A marker's badge, centred on 0,0: the symbol's icon in a frame sized by the symbol.
 *  Settlements and landmarks sit in a roundel (a capital gets a second ring), dungeons and
 *  lairs in a diamond so danger reads apart from towns, and the party in a heavy ring.
 *  Needs <MapArtDefs/> in the same SVG for the icons. */
export function MarkerBadge(props: {
  m: Pick<Marker, "kind" | "symbol">;
  /** Radius of an ordinary (scale 1) marker. */
  r: number;
  ink: string;
  /** Not yet shown to players: drawn in the DM colour with a dashed frame. */
  hidden?: boolean;
  hiddenInk?: string;
  dashed?: boolean;
}) {
  const { m, r: base, ink, hidden, hiddenInk = "var(--th-d600)", dashed } = props;
  const look = markerLook(m);
  const r = base * look.scale;
  const party = look.frame === "party";
  const stroke = hidden ? hiddenInk : party ? "var(--th-a700)" : ink;
  const fill = hidden ? hiddenInk : ink;
  const sw = (party ? 2.5 : 1.5) * Math.max(1, look.scale * 0.9) * (base / 12);
  const dash = dashed && hidden ? `${base * 0.4} ${base * 0.25}` : undefined;
  const icon = r * (look.frame === "diamond" ? 1.35 : 1.5);
  const paper = { fill: "var(--th-s50)", stroke };
  return (
    <g>
      {look.capital && <circle r={r + sw * 2.2} style={paper} strokeWidth={sw} strokeDasharray={dash} />}
      {look.frame === "diamond" ? (
        <rect
          x={-r * 0.92}
          y={-r * 0.92}
          width={r * 1.84}
          height={r * 1.84}
          rx={r * 0.12}
          transform="rotate(45)"
          style={paper}
          strokeWidth={sw}
          strokeDasharray={dash}
        />
      ) : (
        <circle r={party ? r * 1.15 : r} style={paper} strokeWidth={sw} strokeDasharray={dash} />
      )}
      <use href={`#gi-${look.icon}`} x={-icon / 2} y={-icon / 2} width={icon} height={icon} style={{ fill }} />
    </g>
  );
}
