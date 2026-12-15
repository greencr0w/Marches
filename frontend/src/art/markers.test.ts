import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { GAME_ICONS } from "./gameIcons.generated";
import { MARKER_SYMBOLS, SYMBOL_GROUPS, markerLook } from "./markers";

const backend = readFileSync(fileURLToPath(new URL("../../../backend/app/modules/maps/symbols.py", import.meta.url)), "utf8");

describe("marker symbols", () => {
  it("match the backend's list, kind for kind", () => {
    const py = Object.fromEntries([...backend.matchAll(/^\s+"([a-z_]+)": "([a-z]+)",$/gm)].map((m) => [m[1], m[2]]));
    const ts = Object.fromEntries(Object.entries(MARKER_SYMBOLS).map(([id, s]) => [id, s.kind]));
    expect(py).toEqual(ts);
  });

  it("use bundled icons and a picker group", () => {
    const groups = new Set(SYMBOL_GROUPS.map((g) => g.kind));
    for (const [id, s] of Object.entries(MARKER_SYMBOLS)) {
      expect(GAME_ICONS[s.icon], id).toBeDefined();
      expect(groups.has(s.kind), id).toBe(true);
    }
  });

  it("rank settlements by size", () => {
    const size = (id: keyof typeof MARKER_SYMBOLS) => MARKER_SYMBOLS[id].scale;
    expect(size("capital")).toBeGreaterThan(size("city"));
    expect(size("city")).toBeGreaterThan(size("town"));
    expect(size("town")).toBeGreaterThan(size("village"));
    expect(size("village")).toBeGreaterThan(size("hamlet"));
  });

  it("fall back to the kind's icon for markers without a symbol", () => {
    expect(markerLook({ kind: "dungeon", symbol: null })).toMatchObject({ icon: "dungeon-gate", frame: "diamond", scale: 1 });
    expect(markerLook({ kind: "settlement", symbol: "gone" })).toMatchObject({ icon: "village", label: "Settlement" });
    expect(markerLook({ kind: "party", symbol: null }).frame).toBe("party");
    expect(markerLook({ kind: "settlement", symbol: "capital" })).toMatchObject({ capital: true, label: "Capital" });
  });
});
