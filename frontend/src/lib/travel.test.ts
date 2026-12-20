import { describe, expect, it } from "vitest";
import { key } from "./hex";
import { cheapestRoute, hexCost, journey } from "./travel";

const grid = (w: number, h: number, c = 1) => {
  const m = new Map<string, number>();
  for (let q = 0; q < w; q++) for (let r = 0; r < h; r++) m.set(key(q, r), c);
  return m;
};

describe("travel", () => {
  it("prices terrain", () => {
    expect(hexCost({ key: "forest", category: "Forest" })).toBe(1.5);
    expect(hexCost({ key: "ocean", category: "Water" })).toBe(Infinity);
    expect(hexCost({ key: "coast", category: "Water" })).toBe(1);
    expect(hexCost({ key: "x", category: "Unknown" })).toBe(1);
    expect(hexCost(undefined)).toBe(1);
  });

  it("finds the straight route on open ground", () => {
    const r = cheapestRoute({ q: 0, r: 0 }, { q: 4, r: 0 }, grid(6, 3))!;
    expect(r.hexes.map((h) => key(h.q, h.r))).toEqual(["0,0", "1,0", "2,0", "3,0", "4,0"]);
    expect(r.effort).toBe(4);
  });

  it("goes round costly ground and water, and fails when cut off", () => {
    const m = grid(6, 3);
    for (const q of [1, 2, 3]) m.set(key(q, 0), 3);
    const r = cheapestRoute({ q: 0, r: 0 }, { q: 4, r: 0 }, m)!;
    expect(r.effort).toBeLessThan(9);
    expect(r.hexes.some((h) => h.r === 1)).toBe(true);
    const walled = grid(3, 3);
    for (let r2 = -1; r2 < 4; r2++) walled.set(key(1, r2), Infinity);
    expect(cheapestRoute({ q: 0, r: 0 }, { q: 2, r: 0 }, walled)).toBeNull();
    expect(cheapestRoute({ q: 0, r: 0 }, { q: 9, r: 9 }, grid(3, 3))).toBeNull();
  });

  it("counts miles, days and where each night is spent", () => {
    const m = grid(10, 1);
    const r = cheapestRoute({ q: 0, r: 0 }, { q: 9, r: 0 }, m)!;
    // 9 hexes of 6 miles = 54 miles; 24 a day = 3 days, nights after 24 and 48 miles.
    const j = journey(r, m, 6, "normal");
    expect(j).toMatchObject({ miles: 54, days: 3 });
    expect(j.nights.map((h) => h.q)).toEqual([4, 8, 9]);
    expect(journey(r, m, 6, "fast").days).toBe(2);
    const short = cheapestRoute({ q: 0, r: 0 }, { q: 1, r: 0 }, m)!;
    expect(journey(short, m, 6, "normal")).toMatchObject({ miles: 6, days: 1, nights: [{ q: 1, r: 0 }] });
  });
});
