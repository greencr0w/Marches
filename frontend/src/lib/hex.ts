// Axial hex geometry. Matches backend app/modules/maps/hexgrid.py.
export type Orientation = "pointy" | "flat";
export interface Axial {
  q: number;
  r: number;
}

export const DIRECTIONS: Axial[] = [
  { q: 1, r: 0 },
  { q: 1, r: -1 },
  { q: 0, r: -1 },
  { q: -1, r: 0 },
  { q: -1, r: 1 },
  { q: 0, r: 1 },
];

const SQRT3 = Math.sqrt(3);

export const key = (q: number, r: number) => `${q},${r}`;

export function neighbours({ q, r }: Axial): Axial[] {
  return DIRECTIONS.map((d) => ({ q: q + d.q, r: r + d.r }));
}

export function toPixel({ q, r }: Axial, size: number, o: Orientation): [number, number] {
  return o === "pointy"
    ? [size * SQRT3 * (q + r / 2), size * 1.5 * r]
    : [size * 1.5 * q, size * SQRT3 * (r + q / 2)];
}

export function corners(size: number, o: Orientation): [number, number][] {
  const start = o === "pointy" ? 30 : 0;
  return Array.from({ length: 6 }, (_, i) => {
    const a = ((start + 60 * i) * Math.PI) / 180;
    return [size * Math.cos(a), size * Math.sin(a)] as [number, number];
  });
}

export function offsetToAxial(col: number, row: number, o: Orientation): Axial {
  return o === "pointy"
    ? { q: col - (row - (row & 1)) / 2, r: row }
    : { q: col, r: row - (col - (col & 1)) / 2 };
}

export function axialToOffset({ q, r }: Axial, o: Orientation): [number, number] {
  return o === "pointy" ? [q + (r - (r & 1)) / 2, r] : [q, r + (q - (q & 1)) / 2];
}

export function inBounds(a: Axial, o: Orientation, cols: number, rows: number): boolean {
  const [c, r] = axialToOffset(a, o);
  return c >= 0 && c < cols && r >= 0 && r < rows;
}

/** Every hex in the editable area, in offset order. */
export function gridCells(cols: number, rows: number, o: Orientation): Axial[] {
  const out: Axial[] = [];
  for (let row = 0; row < rows; row++) for (let col = 0; col < cols; col++) out.push(offsetToAxial(col, row, o));
  return out;
}

/** The hex under a point (inverse of toPixel), by cube rounding. */
export function pixelToAxial(x: number, y: number, size: number, o: Orientation): Axial {
  const fq = o === "pointy" ? ((SQRT3 / 3) * x - y / 3) / size : ((2 / 3) * x) / size;
  const fr = o === "pointy" ? ((2 / 3) * y) / size : ((-1 / 3) * x + (SQRT3 / 3) * y) / size;
  const fs = -fq - fr;
  let q = Math.round(fq);
  let r = Math.round(fr);
  const s = Math.round(fs);
  const dq = Math.abs(q - fq);
  const dr = Math.abs(r - fr);
  const ds = Math.abs(s - fs);
  if (dq > dr && dq > ds) q = -r - s;
  else if (dr > ds) r = -q - s;
  return { q: q + 0, r: r + 0 }; // + 0 turns -0 into 0
}

/** Hexes on the straight line between two hexes, so a fast drag doesn't skip any. */
export function line(a: Axial, b: Axial): Axial[] {
  const n = (Math.abs(a.q - b.q) + Math.abs(a.r - b.r) + Math.abs(a.q + a.r - b.q - b.r)) / 2;
  if (n === 0) return [a];
  const out: Axial[] = [];
  for (let i = 0; i <= n; i++) {
    const t = i / n;
    const fq = a.q + (b.q - a.q) * t + 1e-6;
    const fr = a.r + (b.r - a.r) * t + 1e-6;
    const fs = -fq - fr;
    let q = Math.round(fq);
    let r = Math.round(fr);
    const s = Math.round(fs);
    if (Math.abs(q - fq) > Math.abs(r - fr) && Math.abs(q - fq) > Math.abs(s - fs)) q = -r - s;
    else if (Math.abs(r - fr) > Math.abs(s - fs)) r = -q - s;
    out.push({ q, r });
  }
  return out;
}

/**
 * Flood fill: every hex connected to `start` (through neighbours) that `same` accepts, inside the
 * editable area. Stops at `limit` hexes so one click can't queue a whole 200×200 map by accident.
 */
export function floodFill(
  start: Axial,
  same: (a: Axial) => boolean,
  o: Orientation,
  cols: number,
  rows: number,
  limit = 2000,
): Axial[] {
  if (!inBounds(start, o, cols, rows) || !same(start)) return [];
  const seen = new Set([key(start.q, start.r)]);
  const out: Axial[] = [];
  const queue = [start];
  while (queue.length && out.length < limit) {
    const a = queue.shift()!;
    out.push(a);
    for (const n of neighbours(a)) {
      const k = key(n.q, n.r);
      if (seen.has(k) || !inBounds(n, o, cols, rows) || !same(n)) continue;
      seen.add(k);
      queue.push(n);
    }
  }
  return out;
}

/** The offset rows and columns that a view box (in SVG units) covers, with a hex of margin. */
export function visibleRange(
  view: { x: number; y: number; w: number; h: number },
  size: number,
  o: Orientation,
  cols: number,
  rows: number,
): { c0: number; c1: number; r0: number; r1: number } {
  const colW = o === "pointy" ? size * SQRT3 : size * 1.5;
  const rowH = o === "pointy" ? size * 1.5 : size * SQRT3;
  const clamp = (n: number, max: number) => Math.min(Math.max(n, 0), max);
  return {
    c0: clamp(Math.floor(view.x / colW) - 2, cols),
    c1: clamp(Math.ceil((view.x + view.w) / colW) + 2, cols),
    r0: clamp(Math.floor(view.y / rowH) - 2, rows),
    r1: clamp(Math.ceil((view.y + view.h) / rowH) + 2, rows),
  };
}

/** "0712", "07 12", "7,12" or "7.12" -> [7, 12]; four or more bare digits split in half. */
export function parseHexLabel(text: string): [number, number] | null {
  const t = text.trim();
  let m = t.match(/^(\d{1,3})\s*[\s,.:/-]\s*(\d{1,3})$/);
  if (m) return [+m[1], +m[2]];
  m = t.match(/^\d{4}$|^\d{6}$/);
  if (m) {
    const half = t.length / 2;
    return [+t.slice(0, half), +t.slice(half)];
  }
  return null;
}

/** Consecutive points that touch, as separate runs: a route clipped by fog becomes several lines. */
export function routeRuns(points: [number, number][]): [number, number][][] {
  const runs: [number, number][][] = [];
  for (const p of points) {
    const run = runs.at(-1);
    const last = run?.at(-1);
    const touches = last && (Math.abs(p[0] - last[0]) + Math.abs(p[1] - last[1]) + Math.abs(p[0] + p[1] - last[0] - last[1])) / 2 === 1;
    if (run && touches) run.push(p);
    else runs.push([p]);
  }
  return runs;
}
