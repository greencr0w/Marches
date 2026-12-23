import { useId, useMemo } from "react";
import { useMapView, useMaps, useTiles } from "../lib/queries";
import { type Axial, type Orientation, corners, key, toPixel } from "../lib/hex";
import { GameIconSvg, terrainFill } from "./MapArt";
import type { GameIcon } from "./gameIcons.generated";
import { type SceneHex, inventScene } from "./scene";
import { TILE_IMAGES, TILE_IMAGE_HEX, terrainArt } from "./terrain";

const R = 40;

/** A decorative patch of painted hexes. Blank hexes are drawn as outlines: unexplored. */
function HexPatch({ hexes, o, view, className }: { hexes: SceneHex[]; o: Orientation; view: [number, number, number, number]; className?: string }) {
  const id = useId();
  const outline = corners(R, o)
    .map((p) => p.map((n) => n.toFixed(1)).join(","))
    .join(" ");
  const img = (R / TILE_IMAGE_HEX) * 2;
  return (
    <svg viewBox={view.join(" ")} preserveAspectRatio="xMidYMid slice" aria-hidden className={`hex-scene ${className ?? ""}`}>
      <defs>
        <polygon id={`${id}h`} points={outline} />
      </defs>
      {hexes.map((h) => {
        const [x, y] = toPixel(h, R, o);
        return (
          <g key={key(h.q, h.r)} transform={`translate(${x.toFixed(1)} ${y.toFixed(1)})`}>
            {h.image ? (
              <image href={h.image} x={-img / 2} y={-img / 2} width={img} height={img} transform={o === "flat" ? "rotate(30)" : undefined} />
            ) : h.color ? (
              <use href={`#${id}h`} style={{ fill: terrainFill(h.color) }} />
            ) : (
              <use href={`#${id}h`} fill="none" stroke="var(--th-t700)" strokeOpacity={0.18} strokeWidth={1} />
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** An invented landscape, always the same for the same seed. For pages with no map of their own. */
export function InventedScene({ seed, frontier = false, className }: { seed: string; frontier?: boolean; className?: string }) {
  const s = useMemo(() => inventScene(seed, frontier), [seed, frontier]);
  const hexes = s.map((h) => ({ q: h.q, r: h.r, image: h.tile ? TILE_IMAGES[h.tile] : undefined }));
  return <HexPatch hexes={hexes} o="pointy" view={frontier ? [-600, -300, 1200, 600] : [-420, -170, 840, 340]} className={className} />;
}

/** Above this many hexes a map is too heavy to fetch just for a banner. */
const MAX_BANNER_HEXES = 10_000;

/** The campaign's own explored land, centred on a hex or on everything revealed so far.
 *  Only ever draws revealed hexes, so a DM's banner matches what players know.
 *  Falls back to an invented scene until enough has been explored. */
export function WorldScene({ cid, hexId, className }: { cid: string; hexId?: string | null; className?: string }) {
  const maps = useMaps(cid);
  const map = maps.data?.find((m) => m.kind === "hex" && m.visible_to_players && !m.parent_map_id && m.cols * m.rows <= MAX_BANNER_HEXES);
  const view = useMapView(map?.id, false);
  const tiles = useTiles(cid);

  const scene = useMemo(() => {
    if (!map || !view.data || !tiles.data) return null;
    const byId = new Map(tiles.data.map((t) => [t.id, t]));
    const known = view.data.cells.filter((x) => x.visibility === "revealed" && x.tile_id);
    const o = map.orientation;
    const at = hexId ? known.find((x) => x.id === hexId) : undefined;
    if (known.length < 12 || (hexId && !at)) return null;
    const pts = known.map((x) => toPixel(x, R, o));
    const [cx, cy] = at ? toPixel(at, R, o) : [pts.reduce((n, p) => n + p[0], 0) / pts.length, pts.reduce((n, p) => n + p[1], 0) / pts.length];
    const near = (a: Axial, w: number, h: number) => {
      const [x, y] = toPixel(a, R, o);
      return Math.abs(x - cx) < w && Math.abs(y - cy) < h;
    };
    const drawn: SceneHex[] = known
      .filter((x) => near(x, 640, 260))
      .map((x) => {
        const t = byId.get(x.tile_id!);
        return { q: x.q, r: x.r, image: (t && terrainArt(t).image) ?? undefined, color: t?.color };
      });
    if (drawn.length < 8) return null;
    // Bare outlines for the land around it that nobody has seen yet.
    const seen = new Set(drawn.map((h) => key(h.q, h.r)));
    const [mq, mr] = o === "pointy" ? [cx / (R * Math.sqrt(3)) - cy / (R * 3), cy / (R * 1.5)] : [cx / (R * 1.5), cy / (R * Math.sqrt(3)) - cx / (R * 3)];
    for (let q = Math.round(mq) - 14; q <= mq + 14; q++)
      for (let r = Math.round(mr) - 10; r <= mr + 10; r++) if (!seen.has(key(q, r)) && near({ q, r }, 480, 220)) drawn.push({ q, r });
    return { drawn, o, view: [cx - 420, cy - 170, 840, 340] as [number, number, number, number] };
  }, [map, view.data, tiles.data, hexId]);

  if (scene) return <HexPatch hexes={scene.drawn} o={scene.o} view={scene.view} className={className} />;
  // Wait for the map before inventing one, so the picture doesn't change under the reader.
  if (maps.isPending || (map && (view.isPending || tiles.isPending))) return null;
  return <InventedScene seed={hexId ?? cid} className={className} />;
}

/** A game-icon on a hex: page headings, dates, places without a picture. */
export function HexEmblem({ icon, size = 48, className = "bg-ink-700 text-parchment-50" }: { icon: GameIcon; size?: number; className?: string }) {
  return (
    <span aria-hidden className={`hex inline-flex shrink-0 items-center justify-center ${className}`} style={{ width: size * 0.88, height: size }}>
      <GameIconSvg name={icon} style={{ width: size * 0.5, height: size * 0.5 }} />
    </span>
  );
}
