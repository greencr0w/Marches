import { describe, expect, it } from "vitest";
import { entriesText, parseEntries } from "./RandomTables";

describe("random table entries", () => {
  it("reads weights and round-trips", () => {
    const es = parseEntries("3: {1d6} wolves\n\n  An owlbear  \n2|Fog");
    expect(es).toEqual([
      { weight: 3, text: "{1d6} wolves" },
      { weight: 1, text: "An owlbear" },
      { weight: 2, text: "Fog" },
    ]);
    expect(parseEntries(entriesText(es))).toEqual(es);
  });
  it("leaves times of day alone", () => {
    expect(parseEntries("At 12:30 a bell rings")).toEqual([{ weight: 1, text: "At 12:30 a bell rings" }]);
  });
});
