import { describe, expect, it } from "vitest";
import { MAX_PIXELS, MAX_SIDE, fileStem, fitSize } from "./exportSvg";

describe("map picture export", () => {
  it("draws at the requested scale when it fits", () => {
    expect(fitSize(1000, 500, 2)).toEqual({ width: 2000, height: 1000 });
  });
  it("shrinks huge maps to what a canvas can hold", () => {
    const s = fitSize(20000, 15000, 2);
    expect(s.width).toBeLessThanOrEqual(MAX_SIDE);
    expect(s.height).toBeLessThanOrEqual(MAX_SIDE);
    expect(s.width * s.height).toBeLessThanOrEqual(MAX_PIXELS * 1.001);
    expect(s.width / s.height).toBeCloseTo(20000 / 15000, 2);
  });
  it("makes safe file names", () => {
    expect(fileStem("The Westmarch: Barrow Downs!")).toBe("the-westmarch-barrow-downs");
    expect(fileStem("Élan Vale")).toBe("elan-vale");
    expect(fileStem("???")).toBe("map");
  });
});
