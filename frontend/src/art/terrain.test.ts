import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { contrast } from "../theme/contrast";
import { THEMES } from "../theme/palettes";
import { GAME_ICONS, ICON_AUTHORS } from "./gameIcons.generated";
import { MARKER_ART, MARKER_SYMBOLS } from "./markers";
import { edgeAngle, seaPath } from "./TileFeatures";
import { CATEGORY_ART, MAP_WASH, TERRAIN_SHADE, TILE_ART, TILE_IMAGES, type TileFeatures, terrainArt } from "./terrain";

const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

// The built-in tiles seeded by the backend: (key, name, category, colour, glyph).
const SEED = [
  ...read("../../../backend/migrations/versions/20261214_0002_seed_builtin_tiles.py").matchAll(
    /\("([a-z-]+)", "[^"]+", "(\w+)", "(#[0-9a-f]{6})", "[^"]*"\)/g,
  ),
].map(([, key, category, color]) => ({ key, category, color }));
// Tiles added in migration 0029: (key, name, category, colour).
const MORE = [
  ...read("../../../backend/migrations/versions/20261217_0029_more_builtin_tiles.py").matchAll(
    /\("([a-z0-9-]+)", "[^"]+", "(\w+)", "(#[0-9a-f]{6})"\)/g,
  ),
].map(([, key, category, color]) => ({ key, category, color }));

// CSS color-mix(in oklab, a p, b): mix in OKLab, then back to sRGB hex.
const toLinear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toSrgb = (c: number) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
function oklab(hex: string): number[] {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => toLinear(v / 255));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}
function fromOklab([L, A, B]: number[]): string {
  const l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3;
  const m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3;
  const s = (L - 0.0894841775 * A - 1.291485548 * B) ** 3;
  const rgb = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
  return "#" + rgb.map((c) => Math.round(Math.min(1, Math.max(0, toSrgb(c))) * 255).toString(16).padStart(2, "0")).join("");
}
const mix = (a: string, b: string, p: number) => {
  const [x, y] = [oklab(a), oklab(b)];
  return fromOklab(x.map((v, i) => v * p + y[i] * (1 - p)));
};

describe("terrain art", () => {
  it("covers every built-in tile and category", () => {
    expect(SEED.length).toBeGreaterThan(20);
    expect(MORE).toHaveLength(61);
    for (const t of [...SEED, ...MORE]) {
      expect(TILE_ART[t.key], t.key).toBeDefined();
      expect(CATEGORY_ART[t.category], t.category).toBeDefined();
    }
  });

  it("only uses bundled icons, each with a credited author", () => {
    const used = [...Object.values(TILE_ART), ...Object.values(CATEGORY_ART)].flatMap((a) => (a.icon ? [a.icon] : []));
    for (const icon of [...used, ...Object.values(MARKER_ART), ...Object.values(MARKER_SYMBOLS).map((s) => s.icon)]) expect(GAME_ICONS[icon], icon).toBeDefined();
    for (const icon of Object.keys(GAME_ICONS)) expect(ICON_AUTHORS[icon as keyof typeof GAME_ICONS]).toBeTruthy();
  });

  it("keeps custom glyphs and falls back to the category's art", () => {
    const custom = { campaign_id: "c1", key: "forest", category: "Forest" };
    expect(terrainArt({ ...custom, glyph: "" })).toEqual({ hatch: "dots", icon: "pine-tree", count: 1, image: null, features: null });
    expect(terrainArt({ ...custom, glyph: "☘" })).toEqual({ hatch: "dots", icon: null, count: 1, image: null, features: null });
    expect(terrainArt({ ...custom, category: "Moon", glyph: "" })).toEqual({ hatch: null, icon: null, count: 1, image: null, features: null });
  });

  it("matches the --map-wash values in index.css", () => {
    const css = read("../index.css");
    expect(css).toMatch(new RegExp(`:root \\{[^}]*--map-wash: ${Math.round(MAP_WASH.light * 100)}%`));
    expect(css).toMatch(new RegExp(`\\[data-mode="dark"\\] \\{[^}]*--map-wash: ${Math.round(MAP_WASH.dark * 100)}%`));
  });
});

// The icon ink must stand out from every built-in terrain in every theme (WCAG 3:1 for graphics).
for (const theme of THEMES)
  for (const mode of ["light", "dark"] as const) {
    const p = theme[mode];
    it(`${theme.name} ${mode}: terrain icons are legible`, () => {
      for (const t of [...SEED, ...MORE]) {
        const fill = mix(mix(t.color, TERRAIN_SHADE, 0.7), p.mapBg, MAP_WASH[mode]);
        expect(contrast(p.t900, fill), `${t.key} fill ${fill}`).toBeGreaterThanOrEqual(3);
      }
    });
  }

describe("painted tile art", () => {
  const rivers = [
    ...read("../../../backend/migrations/versions/20261216_0024_river_tiles.py").matchAll(/\("(river-[a-z-]+)", "[^"]+", "#[0-9a-f]{6}"\)/g),
  ].map(([, key]) => key);

  it("covers every built-in tile, rivers included, and nothing else", () => {
    expect(rivers).toHaveLength(10);
    const keys = [...SEED.map((t) => t.key), ...rivers].sort();
    // Tiles from migration 0029 have no painted art yet: they use the woodcut and drawn features.
    expect(Object.keys(TILE_IMAGES).sort()).toEqual(keys);
    for (const k of rivers) expect(TILE_ART[k], k).toBeDefined();
  });

  it("replaces the woodcut art on built-in tiles only", () => {
    expect(terrainArt({ campaign_id: null, key: "forest", category: "Forest", glyph: "♣" })).toMatchObject({ image: TILE_IMAGES.forest, icon: null, hatch: null });
    expect(terrainArt({ campaign_id: "c1", key: "forest", category: "Forest", glyph: "" }).image).toBeNull();
  });
});

describe("edge-matched features", () => {
  const sides = (f: TileFeatures | undefined) => [...(f?.river ?? []), ...(f?.road ?? []), ...(f?.chasm ?? []), ...(f?.sea ?? []), ...(f?.cliff ?? [])];

  it("sit on painted ground that exists", () => {
    for (const [k, a] of Object.entries(TILE_ART)) if (a.base) expect(TILE_IMAGES[a.base], k).toBeDefined();
  });

  it("only use real edges, once each per feature", () => {
    for (const [k, a] of Object.entries(TILE_ART)) {
      for (const e of sides(a.features)) expect([0, 1, 2, 3, 4, 5], k).toContain(e);
      for (const list of [a.features?.river, a.features?.road, a.features?.sea]) if (list) expect(new Set(list).size, k).toBe(list.length);
    }
  });

  it("gives the river tiles the shapes their names promise", () => {
    const r = (k: string) => TILE_ART[k].features?.river;
    expect(r("river-straight")).toEqual([0, 3]);
    expect(r("river-bend-gentle")).toEqual([0, 2]);
    expect(r("river-bend-sharp")).toEqual([0, 1]);
    expect(r("river-junction-3")).toHaveLength(3);
    expect(r("river-junction-4")).toHaveLength(4);
    expect(r("river-source")).toHaveLength(1);
    expect(r("river-ending")).toHaveLength(1);
  });

  it("puts a sea edge's water on the hex side next door", () => {
    // The shoreline path starts and ends on the corners either side of the sea edges.
    const d = seaPath([0], 40, "pointy");
    const nums = d.match(/-?\d+\.\d+/g)!.map(Number);
    const [x0, y0] = nums;
    expect(Math.hypot(x0, y0)).toBeCloseTo(40, 1);
    expect(Math.atan2(y0, x0) * (180 / Math.PI)).toBeCloseTo(-30, 1);
    expect(edgeAngle(0, "flat")).toBe(30);
  });

  it("is only drawn for built-in tiles", () => {
    expect(terrainArt({ campaign_id: null, key: "river-straight", category: "River", glyph: "" })).toMatchObject({ features: { river: [0, 3] }, image: TILE_IMAGES.plains, icon: null });
    expect(terrainArt({ campaign_id: "c1", key: "river-straight", category: "River", glyph: "" }).features).toBeNull();
  });
});
