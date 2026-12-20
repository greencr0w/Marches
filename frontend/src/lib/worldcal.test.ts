import { describe, expect, it } from "vitest";
import { dayLabel, parts, toDay } from "./worldcal";

const cal = {
  months: [
    { name: "Hammer", days: 30 },
    { name: "Midwinter", days: 1 },
    { name: "Thaw", days: 30 },
  ],
  weekdays: ["Oneday", "Twoday", "Threeday"],
  era: "DR",
  first_weekday: 0,
};

describe("world calendar", () => {
  it("round-trips dates", () => {
    for (const [y, m, d] of [
      [1, 1, 1],
      [1492, 2, 1],
      [1492, 3, 30],
    ]) {
      const n = toDay(cal, y, m, d)!;
      const p = parts(cal, n);
      expect([p.year, p.month, p.day]).toEqual([y, m, d]);
    }
    expect(toDay(cal, 1, 2, 2)).toBeNull();
  });
  it("labels festival days on their own", () => {
    expect(dayLabel(cal, toDay(cal, 1492, 2, 1)!)).toMatch(/, Midwinter, year 1492 DR$/);
    expect(dayLabel(cal, 0)).toBe("Oneday, 1 Hammer, year 1 DR");
  });
});
