import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAction, useNotifications } from "../lib/queries";

export default function NotificationBell() {
  const q = useNotifications();
  const [open, setOpen] = useState(false);
  const read = useAction(() => api.post("/notifications/read", {}), [["notifications"]]);
  const unread = (q.data ?? []).filter((n) => !n.read_at).length;

  return (
    <div className="relative">
      <button
        className="relative rounded px-2 py-1 hover:bg-parchment-200"
        aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
        onClick={() => {
          setOpen(!open);
          if (!open && unread) read.mutate(undefined);
        }}
      >
        🔔
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 rounded-full bg-blood-600 px-1.5 text-[10px] font-bold text-parchment-50">{unread}</span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-1 max-h-96 w-80 overflow-y-auto rounded-lg border border-ink-700/20 bg-parchment-50 shadow-lg">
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
