import { useCallback, useSyncExternalStore } from "react";
import { DEFAULT_THEME, THEMES, type Mode, type ThemeId } from "./palettes";

export type ModePref = Mode | "system";
export interface ThemePref {
  theme: ThemeId;
  mode: ModePref;
}

// Keep the key and shape in sync with the script in public/theme-init.js, which applies
// the saved theme before first paint so there's no flash of the wrong colours.
export const STORAGE_KEY = "marches.theme";

const DEFAULT: ThemePref = { theme: DEFAULT_THEME, mode: "system" };

function read(): ThemePref {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    const theme = THEMES.some((t) => t.id === raw?.theme) ? raw.theme : DEFAULT.theme;
    const mode = ["light", "dark", "system"].includes(raw?.mode) ? raw.mode : DEFAULT.mode;
    return { theme, mode };
  } catch {
    return DEFAULT;
  }
}

const darkQuery = () => window.matchMedia("(prefers-color-scheme: dark)");

export function resolveMode(mode: ModePref): Mode {
  return mode === "system" ? (darkQuery().matches ? "dark" : "light") : mode;
}

export function applyTheme(pref: ThemePref) {
  const el = document.documentElement;
  el.dataset.theme = pref.theme;
  el.dataset.mode = resolveMode(pref.mode);
}

let current = read();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

function subscribe(l: () => void) {
  listeners.add(l);
  return () => listeners.delete(l);
}

/** Starts following OS dark-mode changes and other tabs. Call once at startup. */
export function initTheme() {
  applyTheme(current);
  darkQuery().addEventListener("change", () => {
    if (current.mode !== "system") return;
    applyTheme(current);
    emit();
  });
  window.addEventListener("storage", (e) => {
    if (e.key !== STORAGE_KEY) return;
    current = read();
    applyTheme(current);
    emit();
  });
}

/** Theme + light/dark preference, saved in this browser. */
export function useTheme() {
  const pref = useSyncExternalStore(subscribe, () => current);

  const setPref = useCallback((patch: Partial<ThemePref>) => {
    current = { ...current, ...patch };
    applyTheme(current);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
    } catch {
      /* private mode: still applies for this session */
    }
    emit();
  }, []);

  return { ...pref, resolvedMode: resolveMode(pref.mode), setPref };
}
