import type { SVGProps } from "react";
import { GAME_ICONS, type GameIcon, ICON_VIEWBOX } from "./gameIcons.generated";
import grainUrl from "./grain.png";
import { type Hatch, TERRAIN_SHADE } from "./terrain";

// Ink and texture colours come from the theme, so every colourway gets its own
// engraving: dark ink on light maps, pale ink on dark ones.
const INK = "var(--th-t900)";

const HATCHES: Record<Hatch, { size: number; body: React.ReactNode }> = {
  grass: { size: 9, body: <path d="M1 7l1-3M3 7l0-3.5M6 3l1-2.5M8 3l-.5-2.5" strokeWidth={0.7} fill="none" /> },
  dots: {
    size: 7,
    body: (
      <>
        <circle cx={1.5} cy={1.5} r={0.75} />
        <circle cx={5} cy={5} r={0.75} />
      </>
    ),
  },
  arcs: { size: 9, body: <path d="M0 8q4.5-5 9 0" fill="none" strokeWidth={0.8} /> },
  diagonal: { size: 5, body: <path d="M-1 1l2-2M0 5l5-5M4 6l2-2" strokeWidth={0.8} /> },
  marsh: { size: 9, body: <path d="M1 3h4M5 7.5h3.5" strokeWidth={0.9} /> },
  waves: { size: 9, body: <path d="M0 4.5q2.25-2.5 4.5 0t4.5 0" fill="none" strokeWidth={0.8} /> },
  stipple: {
    size: 8,
    body: (
      <>
        <circle cx={2} cy={3} r={0.55} />
        <circle cx={6} cy={7} r={0.45} />
        <circle cx={6.5} cy={1.5} r={0.35} />
      </>
    ),
  },
  cross: { size: 8, body: <path d="M0 0l8 8M8 0l-8 8" strokeWidth={0.5} /> },
  snow: {
    size: 10,
    body: <path d="M2 2.5h2M3 1.5v2M7 7.5h2M8 6.5v2" strokeWidth={0.6} />,
  },
};

/** Shared <defs> for the hex map: icon symbols, terrain hatching and paper grain. */
export function MapArtDefs() {
  return (
    <>
      {(Object.keys(GAME_ICONS) as GameIcon[]).map((name) => (
        <symbol key={name} id={`gi-${name}`} viewBox={ICON_VIEWBOX} dangerouslySetInnerHTML={{ __html: GAME_ICONS[name] }} />
      ))}
      <MapPatternDefs />
    </>
  );
}

/** Just the hatching, grain and fog patterns (no icons), for small previews. */
export function MapPatternDefs() {
  return (
    <>
      {(Object.keys(HATCHES) as Hatch[]).map((h) => (
        <pattern key={h} id={`hatch-${h}`} width={HATCHES[h].size} height={HATCHES[h].size} patternUnits="userSpaceOnUse">
          <g stroke={INK} fill={INK} style={{ opacity: "var(--map-hatch)" }}>
            {HATCHES[h].body}
          </g>
        </pattern>
      ))}
      <pattern id="grain" width={96} height={96} patternUnits="userSpaceOnUse">
        <image href={grainUrl} width={96} height={96} />
      </pattern>
      <pattern id="fog-hatch" width={7} height={7} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <line x1={0} y1={0} x2={0} y2={7} stroke={INK} strokeWidth={1.5} style={{ opacity: 0.16 }} />
      </pattern>
    </>
  );
}

/** One game-icon, usable inside the map SVG (needs MapArtDefs) or anywhere else. */
export function GameIconSvg({ name, ...rest }: { name: GameIcon } & SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox={ICON_VIEWBOX} aria-hidden fill="currentColor" {...rest}>
      <g dangerouslySetInnerHTML={{ __html: GAME_ICONS[name] }} />
    </svg>
  );
}

/** Hex fill for a tile colour: darkened and blended into the theme's map colour, so the
 *  land takes on each colourway (cold in Frost, warm in Ember) and stays muted in dark mode.
 *  The fixed umber only deepens the tile's own colour; the theme decides the rest. */
export const terrainFill = (tileColor: string) =>
  `color-mix(in oklab, color-mix(in oklab, ${tileColor} 70%, ${TERRAIN_SHADE}) var(--map-wash), var(--th-map-bg))`;
