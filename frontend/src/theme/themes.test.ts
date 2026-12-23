import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { contrast, mix } from "./contrast";
import { THEMES, themesCss } from "./palettes";

const cssPath = fileURLToPath(new URL("./themes.css", import.meta.url));

describe("themes.css", () => {
  it("is generated from palettes.ts (run `npm run themes` after editing palettes)", () => {
    if (process.env.UPDATE_THEMES) writeFileSync(cssPath, themesCss());
    expect(readFileSync(cssPath, "utf8")).toBe(themesCss());
  });
});

// WCAG AA: 4.5:1 for body text, 3:1 for large text and UI shapes.
const TEXT = 4.5;
const UI = 3;

for (const theme of THEMES)
  for (const mode of ["light", "dark"] as const) {
    const p = theme[mode];
    describe(`${theme.name} ${mode}`, () => {
      const pairs: [string, string, string, number][] = [
        ["body text on page", p.t900, p.s100, TEXT],
        ["body text on card", p.t900, p.s50, TEXT],
        ["body text on hover", p.t900, p.s200, TEXT],
        ["body text on chip", p.t900, p.s300, TEXT],
        ["secondary text on page", p.t700, p.s100, TEXT],
        ["secondary text on card", p.t700, p.s50, TEXT],
        ["muted text on page", p.t500, p.s100, TEXT],
        ["muted text on card", p.t500, p.s50, TEXT],
        ["accent text on card", p.a700, p.s50, TEXT],
        ["accent text on page", p.a700, p.s100, TEXT],
        ["danger text on card", p.d600, p.s50, TEXT],
        ["danger text on page", p.d600, p.s100, TEXT],
        ["primary button label", p.s50, p.a600, TEXT],
        ["primary button hover label", p.s50, p.a700, TEXT],
        ["danger button hover label", p.s50, p.d600, TEXT],
        ["active nav label", p.s50, p.t700, TEXT],
        ["DM-only badge", p.s50, p.t900, TEXT],
        ["review badge", p.warnText, p.warnBg, TEXT],
        ["good-news badge (.badge-ok)", p.a700, mix(p.a600, p.s50, 0.14), TEXT],
        ["bad-news badge (.badge-bad)", p.d600, mix(p.d600, p.s50, 0.1), TEXT],
        ["plain badge", p.t900, p.s200, TEXT],
        ["menu link on hover", p.t900, p.s200, TEXT],
        ["DM note text", p.t900, mix(p.d600, p.s50, 0.05), TEXT],
        ["muted text in a DM note", p.t500, mix(p.d600, p.s50, 0.05), TEXT],
        ["not-yet-ready button label", mix(p.t700, p.s200, 0.7), p.s200, UI],
        ["filled seat", p.a600, p.s50, UI],
        ["focused input border", p.a600, p.s50, UI],
        ["map selection outline", p.d600, p.mapBg, UI],
        ["map coordinates on map", p.t500, p.mapBg, TEXT],
        ["chronicle text on card", p.t900, p.s50, 7], // long-form reading: aim for AAA
      ];
      for (const [what, fg, bg, min] of pairs)
        it(`${what} ≥ ${min}:1`, () => expect(contrast(fg, bg)).toBeGreaterThanOrEqual(min));

      it("fog is distinguishable from the map background", () =>
        expect(contrast(p.fog, p.mapBg)).toBeGreaterThanOrEqual(1.4));
    });
  }

describe("theme-init.js", () => {
  it("knows every theme id (it runs before the app to avoid a flash)", () => {
    const js = readFileSync(fileURLToPath(new URL("../../public/theme-init.js", import.meta.url)), "utf8");
    const ids = JSON.parse(js.match(/var themes = (\[[^\]]*\])/)![1]);
    expect(ids).toEqual(THEMES.map((t) => t.id));
  });
});
