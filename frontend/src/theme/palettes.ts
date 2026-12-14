// Colour themes. Every theme has a light and a dark palette with the same roles, so
// components only ever use the role tokens (parchment = surfaces, ink = text,
// moss = primary accent, blood = danger/DM). themes.css is generated from this file
// with `npm run themes`, and a test fails if the two drift apart.

export type ThemeId = "parchment" | "frost" | "verdant" | "arcane" | "ember" | "tide";
export type Mode = "light" | "dark";

export interface Palette {
  /** surfaces: 50 = cards/inputs, 100 = page, 200 = hover/subtle, 300 = chips */
  s50: string;
  s100: string;
  s200: string;
  s300: string;
  /** text: 500 = muted, 700 = secondary, 900 = body */
  t500: string;
  t700: string;
  t900: string;
  /** primary accent (buttons, "Canon", links) */
  a600: string;
  a700: string;
  /** danger / DM-only / selection */
  d600: string;
  /** "awaiting review" badge */
  warnBg: string;
  warnText: string;
  /** hex map */
  mapBg: string;
  fog: string;
}

export interface Theme {
  id: ThemeId;
  name: string;
  blurb: string;
  light: Palette;
  dark: Palette;
}

export const THEMES: Theme[] = [
  {
    id: "parchment",
    name: "Parchment",
    blurb: "Sepia, moss and crimson",
    light: {
      s50: "#fbf7ee", s100: "#f4ecd8", s200: "#e8dbb9", s300: "#d8c592",
      t500: "#6b5a45", t700: "#4a3c2c", t900: "#2b2219",
      a600: "#4f7a41", a700: "#3f6334", d600: "#9b3b2f",
      warnBg: "#f6dc8f", warnText: "#5c3d06",
      mapBg: "#efe6cf", fog: "#c9bfa8",
    },
    dark: {
      s50: "#27221c", s100: "#1c1814", s200: "#373027", s300: "#4b4134",
      t500: "#ab9b7f", t700: "#d8cbaf", t900: "#f2e9d6",
      a600: "#93c177", a700: "#a9d28f", d600: "#e8826f",
      warnBg: "#5a4415", warnText: "#f6dc8f",
      mapBg: "#15120f", fog: "#433b31",
    },
  },
  {
    id: "frost",
    name: "Frost",
    blurb: "Slate grey and steel blue",
    light: {
      s50: "#f8fafc", s100: "#edf1f5", s200: "#dae2eb", s300: "#c3cfdc",
      t500: "#556274", t700: "#35404d", t900: "#19212b",
      a600: "#2d6390", a700: "#224e72", d600: "#b13838",
      warnBg: "#f8e3a3", warnText: "#5a3e05",
      mapBg: "#e3e9f0", fog: "#b7c3d1",
    },
    dark: {
      s50: "#1a2029", s100: "#12161c", s200: "#27303c", s300: "#374253",
      t500: "#8f9bad", t700: "#c4cdd9", t900: "#e9eef4",
      a600: "#80b4de", a700: "#9fc7e8", d600: "#f08383",
      warnBg: "#55430f", warnText: "#f8e3a3",
      mapBg: "#0d1015", fog: "#333d4b",
    },
  },
  {
    id: "verdant",
    name: "Verdant",
    blurb: "Forest green and old gold",
    light: {
      s50: "#f7f9f2", s100: "#e9efdf", s200: "#d6e0c6", s300: "#bdcca6",
      t500: "#54644a", t700: "#36452d", t900: "#1c2617",
      a600: "#7d5410", a700: "#65430c", d600: "#a5342a",
      warnBg: "#f3dd94", warnText: "#563c06",
      mapBg: "#e0e8d3", fog: "#b0bf9a",
    },
    dark: {
      s50: "#1a2219", s100: "#111710", s200: "#253123", s300: "#354531",
      t500: "#90a282", t700: "#c5d3b4", t900: "#e7eedc",
      a600: "#dcab52", a700: "#e8c074", d600: "#ee7d6e",
      warnBg: "#534412", warnText: "#f3dd94",
      mapBg: "#0c110b", fog: "#334230",
    },
  },
  {
    id: "arcane",
    name: "Arcane",
    blurb: "Twilight violet and rose",
    light: {
      s50: "#faf8fd", s100: "#f1edf8", s200: "#e2daf0", s300: "#ccbee4",
      t500: "#625777", t700: "#41385a", t900: "#221c33",
      a600: "#6a45a7", a700: "#563889", d600: "#a63058",
      warnBg: "#f5df9b", warnText: "#593d06",
      mapBg: "#e9e3f3", fog: "#c0b4d6",
    },
    dark: {
      s50: "#1f1a2a", s100: "#15121d", s200: "#2c263a", s300: "#3e3651",
      t500: "#9c91b4", t700: "#cec4e3", t900: "#eee9f7",
      a600: "#b59ce7", a700: "#c8b5f0", d600: "#f282a6",
      warnBg: "#544313", warnText: "#f5df9b",
      mapBg: "#0f0d15", fog: "#3a3249",
    },
  },
  {
    id: "ember",
    name: "Ember",
    blurb: "Desert clay and burnt orange",
    light: {
      s50: "#fdf8f4", s100: "#f7ebe0", s200: "#edd7c3", s300: "#dfbd9e",
      t500: "#6d5445", t700: "#4d382b", t900: "#2c1d14",
      a600: "#a3461c", a700: "#843816", d600: "#99223f",
      warnBg: "#f5df95", warnText: "#563b05",
      mapBg: "#f1e1d2", fog: "#d0b59f",
    },
    dark: {
      s50: "#251c16", s100: "#1a1310", s200: "#35281f", s300: "#49372b",
      t500: "#ad917b", t700: "#ddc4ae", t900: "#f6e8db",
      a600: "#ee9668", a700: "#f3ad87", d600: "#f3859d",
      warnBg: "#574313", warnText: "#f5df95",
      mapBg: "#120d0a", fog: "#45362b",
    },
  },
  {
    id: "tide",
    name: "Tide",
    blurb: "Sea glass and deep teal",
    light: {
      s50: "#f5fafa", s100: "#e5f0f0", s200: "#cee2e2", s300: "#afcecf",
      t500: "#4b6365", t700: "#2e4547", t900: "#142527",
      a600: "#136d6c", a700: "#0e5756", d600: "#ad3e37",
      warnBg: "#f4df98", warnText: "#563c06",
      mapBg: "#dae9e9", fog: "#a6c3c4",
    },
    dark: {
      s50: "#142122", s100: "#0e1718", s200: "#1f3032", s300: "#2c4346",
      t500: "#83a2a3", t700: "#b9d4d3", t900: "#e0f1f0",
      a600: "#5ec5c0", a700: "#86d5d1", d600: "#f18b80",
      warnBg: "#4f4212", warnText: "#f4df98",
      mapBg: "#081011", fog: "#2a4043",
    },
  },
];

export const DEFAULT_THEME: ThemeId = "parchment";

const VARS: [keyof Palette, string][] = [
  ["s50", "--th-s50"], ["s100", "--th-s100"], ["s200", "--th-s200"], ["s300", "--th-s300"],
  ["t500", "--th-t500"], ["t700", "--th-t700"], ["t900", "--th-t900"],
  ["a600", "--th-a600"], ["a700", "--th-a700"], ["d600", "--th-d600"],
  ["warnBg", "--th-warn-bg"], ["warnText", "--th-warn-text"],
  ["mapBg", "--th-map-bg"], ["fog", "--th-fog"],
];

/** The CSS for every theme × mode. Written to src/theme/themes.css by `npm run themes`. */
export function themesCss(): string {
  const block = (sel: string, p: Palette, mode: Mode) =>
    `${sel} {\n  color-scheme: ${mode};\n${VARS.map(([k, v]) => `  ${v}: ${p[k]};`).join("\n")}\n}\n`;
  const out = ["/* Generated from src/theme/palettes.ts by `npm run themes`. Do not edit by hand. */\n"];
  const def = THEMES.find((t) => t.id === DEFAULT_THEME)!;
  out.push(block(":root", def.light, "light"));
  for (const t of THEMES)
    for (const mode of ["light", "dark"] as const)
      out.push(block(`:root[data-theme="${t.id}"][data-mode="${mode}"]`, t[mode], mode));
  return out.join("\n");
}
