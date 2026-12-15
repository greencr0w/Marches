import { describe, expect, it } from "vitest";
import { forceLayout } from "./layout";

describe("forceLayout", () => {
  it("is deterministic and stays inside the box", () => {
    const edges: [number, number][] = [[0, 1], [1, 2], [2, 0], [3, 4]];
    const a = forceLayout(5, edges, { width: 600, height: 400 });
    const b = forceLayout(5, edges, { width: 600, height: 400 });
    expect(a).toEqual(b);
    for (const p of a) {
      expect(p.x).toBeGreaterThanOrEqual(20);
      expect(p.x).toBeLessThanOrEqual(580);
      expect(p.y).toBeGreaterThanOrEqual(20);
      expect(p.y).toBeLessThanOrEqual(380);
    }
  });

  it("keeps linked pages closer than unlinked ones", () => {
    const p = forceLayout(4, [[0, 1]], { width: 800, height: 800 });
    const d = (i: number, j: number) => Math.hypot(p[i].x - p[j].x, p[i].y - p[j].y);
    expect(d(0, 1)).toBeLessThan(d(2, 3));
  });

  it("handles tiny graphs", () => {
    expect(forceLayout(0, [], { width: 100, height: 100 })).toEqual([]);
    expect(forceLayout(1, [], { width: 100, height: 100 })).toEqual([{ x: 50, y: 50 }]);
  });
});
