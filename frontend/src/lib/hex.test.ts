import { describe, expect, it } from "vitest";
import { axialToOffset, neighbours, offsetToAxial, toPixel } from "./hex";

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
});
