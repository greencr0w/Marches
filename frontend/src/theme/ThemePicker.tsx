import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { THEMES } from "./palettes";
import { type ModePref, useTheme } from "./useTheme";

const MODES: { id: ModePref; label: string; icon: string }[] = [
  { id: "light", label: "Light", icon: "☀" },
  { id: "dark", label: "Dark", icon: "☾" },
  { id: "system", label: "System", icon: "◐" },
];

/** Header button that opens the theme and light/dark chooser. */
export default function ThemePicker({ className = "", popover = "right-0 mt-2", compact }: { className?: string; popover?: string; compact?: boolean }) {
  const { theme, mode, resolvedMode, setPref } = useTheme();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div ref={root} className={className || "relative"}>
      <button
        type="button"
        className="btn px-2"
        aria-haspopup="dialog"
        aria-expanded={open}
        title="Appearance"
        onClick={() => setOpen((o) => !o)}
      >
        <span aria-hidden>{resolvedMode === "dark" ? "☾" : "☀"}</span>
        <span className={compact ? "sr-only" : "sr-only sm:not-sr-only"}>Theme</span>
      </button>
      {open && (
        <div
          role="dialog"
          aria-label="Appearance"
          className={`card absolute z-50 w-72 space-y-3 p-3 text-left shadow-lg ${popover}`}
        >
          <fieldset>
            <legend className="mb-1 text-xs font-semibold tracking-wide text-ink-500 uppercase">Mode</legend>
            <div className="flex gap-1" role="radiogroup">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  role="radio"
                  aria-checked={mode === m.id}
                  onClick={() => setPref({ mode: m.id })}
                  className={`btn flex-1 justify-center ${mode === m.id ? "is-on" : ""}`}
                >
                  <span aria-hidden>{m.icon}</span> {m.label}
                </button>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-1 text-xs font-semibold tracking-wide text-ink-500 uppercase">Theme</legend>
            <div className="grid grid-cols-2 gap-1.5" role="radiogroup">
              {THEMES.map((t) => {
                const p = t[resolvedMode];
                const active = theme === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    title={t.blurb}
                    onClick={() => setPref({ theme: t.id })}
                    className={`flex items-center gap-2 rounded-md border p-1.5 text-left text-sm ${
                      active ? "border-moss-600 ring-2 ring-moss-600" : "border-ink-700/20 hover:bg-parchment-200"
                    }`}
                  >
                    <span
                      aria-hidden
                      className="flex h-7 w-7 shrink-0 overflow-hidden rounded border border-ink-700/30"
                      style={{ background: p.s100 }}
                    >
                      <span className="m-auto h-3 w-3 rounded-full" style={{ background: p.a600 }} />
                      <span className="w-1.5" style={{ background: p.d600 }} />
                    </span>
                    <span className="font-medium">{t.name}</span>
                  </button>
                );
              })}
            </div>
          </fieldset>
          <p className="flex justify-between text-xs text-ink-500">
            <span>Saved in this browser.</span>
            <Link to="/credits" className="underline hover:text-moss-700" onClick={() => setOpen(false)}>
              Art credits
            </Link>
          </p>
        </div>
      )}
    </div>
  );
}
