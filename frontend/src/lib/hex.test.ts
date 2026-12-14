import { describe, expect, it } from "vitest";
import { axialToOffset, floodFill, key, line, neighbours, offsetToAxial, parseHexLabel, pixelToAxial, routeRuns, toPixel, visibleRange } from "./hex";

describe("hex maths", () => {
  it("round-trips offset and axial coordinates", () => {
    for (const o of ["pointy", "flat"] as const)
      for (let c = -3; c < 8; c++)
        for (let r = -3; r < 8; r++) expect(axialToOffset(offsetToAxial(c, r, o), o)).toEqual([c, r]);
  });

  it("puts neighbours one hex-width away", () => {
    const size = 10;
    const [x0, y0] = toPixel({ q: 0, r: 0 }, size, "pointy");
    for (const n of neighbours({ q: 0, r: 0 })) {
      const [x, y] = toPixel(n, size, "pointy");
      expect(Math.hypot(x - x0, y - y0)).toBeCloseTo(size * Math.sqrt(3));
    }
  });

  it("finds the hex under a point", () => {
    for (const o of ["pointy", "flat"] as const)
      for (let q = -4; q < 5; q++)
        for (let r = -4; r < 5; r++) {
          const [x, y] = toPixel({ q, r }, 40, o);
          expect(pixelToAxial(x + 5, y - 7, 40, o)).toEqual({ q, r });
        }
  });

  it("draws unbroken lines", () => {
    const l = line({ q: 0, r: 0 }, { q: 4, r: -2 });
    expect(l[0]).toEqual({ q: 0, r: 0 });
    expect(l.at(-1)).toEqual({ q: 4, r: -2 });
    for (let i = 1; i < l.length; i++)
      expect(neighbours(l[i - 1]).some((n) => n.q === l[i].q && n.r === l[i].r)).toBe(true);
  });

  it("flood fills a bounded region and respects the limit", () => {
    const all = floodFill({ q: 0, r: 0 }, () => true, "pointy", 5, 4);
    expect(all).toHaveLength(20);
    const wall = new Set([key(2, 0), key(1, 1), key(1, 2), key(0, 3)]);
    const left = floodFill({ q: 0, r: 0 }, (a) => !wall.has(key(a.q, a.r)), "pointy", 5, 4);
    expect(left.length).toBeLessThan(20);
    expect(floodFill({ q: 0, r: 0 }, () => true, "pointy", 50, 50, 100)).toHaveLength(100);
  });

  it("limits rendering to the visible part of the grid", () => {
    const r = visibleRange({ x: 0, y: 0, w: 400, h: 300 }, 40, "pointy", 200, 200);
    expect(r.c1 - r.c0).toBeLessThan(12);
    expect(r.r1 - r.r0).toBeLessThan(12);
  });
});

describe("parseHexLabel", () => {
  it("reads the printed four-digit label as column then row", () => {
    expect(parseHexLabel("0712")).toEqual([7, 12]);
    expect(parseHexLabel(" 0003 ")).toEqual([0, 3]);
    expect(parseHexLabel("101112")).toEqual([101, 112]);
  });
  it("accepts separators", () => {
    expect(parseHexLabel("7,12")).toEqual([7, 12]);
    expect(parseHexLabel("7 12")).toEqual([7, 12]);
    expect(parseHexLabel("07.12")).toEqual([7, 12]);
  });
  it("rejects anything else", () => {
    for (const t of ["", "712", "abcd", "1,2,3", "-1,2"]) expect(parseHexLabel(t)).toBeNull();
  });
});

describe("routeRuns", () => {
  it("keeps a connected route as one run", () => {
    expect(routeRuns([[0, 0], [1, 0], [1, 1]])).toEqual([[[0, 0], [1, 0], [1, 1]]]);
  });
  it("splits where fog removed hexes from the middle", () => {
    expect(routeRuns([[0, 0], [1, 0], [3, 0], [4, 0]])).toEqual([[[0, 0], [1, 0]], [[3, 0], [4, 0]]]);
  });
});
