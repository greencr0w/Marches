import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import { api } from "../lib/api";
import { useAction, useNotifications } from "../lib/queries";

export default function NotificationBell({ label = "" }: { label?: string }) {
  const q = useNotifications();
  const [open, setOpen] = useState(false);
  const read = useAction(() => api.post("/notifications/read", {}), [["notifications"]]);
  const unread = (q.data ?? []).filter((n) => !n.read_at).length;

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
    <div ref={root} className="relative">
      <button
        className={`nav-link w-full ${label ? "lg:justify-center" : ""}`}
        aria-expanded={open}
        aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
        onClick={() => {
          setOpen(!open);
          if (!open && unread) read.mutate(undefined);
        }}
      >
        <GameIconSvg name="ringing-bell" className="h-5 w-5 shrink-0" />
        <span className={`hidden lg:inline ${label}`}>Notifications</span>
        {unread > 0 && (
          <span className="absolute top-0 right-0 rounded-full bg-blood-600 px-1.5 text-[11px] leading-4 font-bold text-parchment-50 lg:top-1/2 lg:-translate-y-1/2 lg:right-2">{unread}</span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-1 max-h-96 w-80 max-w-[calc(100vw-1.5rem)] lg:top-0 lg:right-auto lg:left-full lg:ml-2 lg:mt-0 overflow-y-auto rounded-lg border border-ink-700/20 bg-parchment-50 shadow-lg">
          {(q.data ?? []).length === 0 && <p className="p-4 text-sm text-ink-500">Nothing yet.</p>}
          {q.data?.map((n) => (
            <Link
              key={n.id}
              to={n.link || "#"}
              onClick={() => setOpen(false)}
              className={`block border-b border-ink-700/10 px-3 py-2 text-sm hover:bg-parchment-200 ${n.read_at ? "text-ink-500" : ""}`}
            >
              {n.text}
              <span className="block text-xs text-ink-500">{new Date(n.created_at).toLocaleString()}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
