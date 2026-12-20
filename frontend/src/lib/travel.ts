/** Overland travel over the hexes a viewer can see: cheapest route, miles and days. */
import { type Axial, key, neighbours } from "./hex";

export type Pace = "slow" | "normal" | "fast";
/** Miles a day on foot or horseback at each pace (D&D 5e travel pace). */
export const PACE_MILES: Record<Pace, number> = { slow: 18, normal: 24, fast: 30 };

/** How much longer a hex of this terrain takes than open ground. Infinity: can't walk it. */
export const TERRAIN_COST: Record<string, number> = {
  road: 0.75,
  plains: 1,
  desert: 1,
  coast: 1,
  magical: 1,
  forest: 1.5,
  hills: 1.5,
  tundra: 1.5,
  wasteland: 1.5,
  river: 1.5,
  jungle: 2,
  mountains: 2,
  swamp: 2,
  underground: 2,
  water: Infinity,
};

/** Tiles that look like water but can be walked: a shoreline. */
const WALKABLE_KEYS = new Set(["coast", "beach"]);

export function hexCost(tile: { key: string; category: string } | undefined): number {
  if (!tile) return 1;
  if (WALKABLE_KEYS.has(tile.key)) return 1;
  return TERRAIN_COST[tile.category.toLowerCase()] ?? 1;
}

export interface Route {
  hexes: Axial[];
  /** Effort in "open ground hexes": a forest hex counts 1.5. */
  effort: number;
}

/**
 * Cheapest route from a to b over the hexes in `cost` (hexes missing from it, or costing
 * Infinity, can't be entered). Entering a hex costs that hex's cost. null when there's no way.
 */
export function cheapestRoute(a: Axial, b: Axial, cost: Map<string, number>): Route | null {
  const goal = key(b.q, b.r);
  const start = key(a.q, a.r);
  if (!cost.has(start) || !Number.isFinite(cost.get(goal) ?? Infinity)) return null;
  const best = new Map<string, number>([[start, 0]]);
  const from = new Map<string, string>();
  const heap = new Heap();
  heap.push(0, a);
  while (heap.size) {
    const [d, cur] = heap.pop();
    const k = key(cur.q, cur.r);
    if (d > (best.get(k) ?? Infinity)) continue;
    if (k === goal) break;
    for (const n of neighbours(cur)) {
      const nk = key(n.q, n.r);
      const c = cost.get(nk);
      if (c === undefined || !Number.isFinite(c)) continue;
      const nd = d + c;
      if (nd < (best.get(nk) ?? Infinity)) {
        best.set(nk, nd);
        from.set(nk, k);
        heap.push(nd, n);
      }
    }
  }
  if (!best.has(goal)) return null;
  const hexes: Axial[] = [];
  for (let k: string | undefined = goal; k; k = from.get(k)) {
    const [q, r] = k.split(",").map(Number);
    hexes.unshift({ q, r });
    if (k === start) break;
  }
  return { hexes, effort: best.get(goal)! };
}

export interface Journey {
  miles: number;
  /** Travel days, rounded up to a whole day. */
  days: number;
  /** Where the party is at the end of each day (the last is the destination). */
  nights: Axial[];
}

/** Turn a route into miles and days at a pace, with where each day ends. */
export function journey(route: Route, cost: Map<string, number>, hexMiles: number, pace: Pace): Journey {
  const perDay = PACE_MILES[pace];
  const nights: Axial[] = [];
  let effort = 0;
  route.hexes.slice(1).forEach((h, i, rest) => {
    const before = effort;
    effort += (cost.get(key(h.q, h.r)) ?? 1) * hexMiles;
    if (Math.floor(effort / perDay) > Math.floor(before / perDay) && i < rest.length - 1) nights.push(h);
  });
  const days = Math.max(1, Math.ceil(effort / perDay - 1e-9));
  while (nights.length < days - 1) nights.push(route.hexes.at(-1)!);
  nights.splice(days - 1);
  nights.push(route.hexes.at(-1)!);
  return { miles: Math.round((route.hexes.length - 1) * hexMiles), days, nights };
}

class Heap {
  private items: [number, Axial][] = [];
  get size() {
    return this.items.length;
  }
  push(p: number, v: Axial) {
    const a = this.items;
    a.push([p, v]);
    let i = a.length - 1;
    while (i > 0) {
      const up = (i - 1) >> 1;
      if (a[up][0] <= a[i][0]) break;
      [a[up], a[i]] = [a[i], a[up]];
      i = up;
    }
  }
  pop(): [number, Axial] {
    const a = this.items;
    const top = a[0];
    const last = a.pop()!;
    if (a.length) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1;
        const r = l + 1;
        let m = i;
        if (l < a.length && a[l][0] < a[m][0]) m = l;
        if (r < a.length && a[r][0] < a[m][0]) m = r;
        if (m === i) break;
        [a[m], a[i]] = [a[i], a[m]];
        i = m;
      }
    }
    return top;
  }
}
