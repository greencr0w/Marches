import { describe, expect, it } from "vitest";
import { inventScene } from "./scene";
import { TILE_IMAGES } from "./terrain";

const seeds = Array.from({ length: 40 }, (_, i) => `campaign-${i}`);

describe("invented banner scenes", () => {
  it("are the same every time for a seed, and differ between seeds", () => {
    expect(inventScene("a")).toEqual(inventScene("a"));
    expect(inventScene("a")).not.toEqual(inventScene("b"));
  });

  it("only use terrain that has a painted tile", () => {
    for (const s of seeds) for (const h of inventScene(s)) expect(TILE_IMAGES[h.tile!], h.tile!).toBeDefined();
  });

  it("leave some land unexplored when they have a frontier, but never all of it", () => {
    for (const s of seeds) {
      const known = inventScene(s, true).filter((h) => h.tile).length;
      expect(known).toBeGreaterThan(20);
      expect(known).toBeLessThan(inventScene(s, true).length);
    }
  });
});
