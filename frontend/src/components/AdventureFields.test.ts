import { describe, expect, it } from "vitest";
import type { AdventureFieldDef } from "../lib/types";
import { fieldFilters, formatFieldValue } from "./AdventureFields";

const def = (o: Partial<AdventureFieldDef>): AdventureFieldDef => ({
  id: o.key ?? "x",
  key: "x",
  label: "X",
  kind: "text",
  options: [],
  min_value: null,
  max_value: null,
  required: false,
  dm_only: false,
  filterable: true,
  position: 0,
  ...o,
});

describe("adventure field filters", () => {
  const defs = [
    def({
      key: "danger",
      label: "Danger",
      kind: "number",
      min_value: 1,
      max_value: 5,
    }),
    def({ key: "region", kind: "select", options: ["North"] }),
  ];
  it("builds API filters from the board controls", () => {
    expect(fieldFilters(defs, { danger: "3", region: "North" })).toEqual([
      "danger:<=3",
      "region:North",
    ]);
    expect(fieldFilters(defs, { danger: "2", danger__op: ">=" })).toEqual([
      "danger:>=2",
    ]);
    expect(fieldFilters(defs, { danger: "2", danger__op: "=" })).toEqual([
      "danger:2",
    ]);
    expect(fieldFilters(defs, { danger: "" })).toEqual([]);
  });
  it("formats values", () => {
    expect(formatFieldValue(defs[0], 3)).toBe("3 of 5");
    expect(formatFieldValue(def({ kind: "boolean" }), true)).toBe("Yes");
    expect(formatFieldValue(defs[1], undefined)).toBe("—");
  });
});
