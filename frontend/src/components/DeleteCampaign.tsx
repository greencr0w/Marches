import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import type { Campaign } from "../lib/types";
import { ErrorText } from "./ui";

/** Admin-only: deletes the campaign and everything in it. The admin must type its name first. */
export function DeleteCampaign({ c }: { c: Campaign }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const nav = useNavigate();
  const qc = useQueryClient();
  const del = useAction(() => api.del(`/campaigns/${c.id}?confirm=${encodeURIComponent(typed)}`), [["campaigns"]]);
  const matches = typed.trim() === c.name.trim();

  return (
    <section className="card space-y-3 border border-blood-600/40">
      <h2 className="text-lg font-semibold text-blood-600">Delete campaign</h2>
      <p className="text-sm">
        Deletes <strong>{c.name}</strong> for everyone: its maps, characters, adventures, rewards, items, wiki,
        chronicle and uploaded images. Player accounts stay. This can't be undone.
      </p>
      {!open ? (
        <button className="btn btn-danger" onClick={() => setOpen(true)}>
          Delete this campaign…
        </button>
      ) : (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!matches) return;
            del.mutate(undefined, {
              onSuccess: () => {
                qc.removeQueries({ queryKey: ["campaign", c.id] });
                nav("/", { replace: true });
              },
            });
          }}
        >
          <label className="block space-y-1 text-sm">
            <span>
              Type <strong>{c.name}</strong> to confirm
            </span>
            <input className="input sm:w-96" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
          </label>
          <div className="flex gap-2">
            <button type="submit" className="btn btn-danger" disabled={!matches || del.isPending}>
              {del.isPending ? "Deleting…" : "Delete forever"}
            </button>
            <button type="button" className="btn" onClick={() => (setOpen(false), setTyped(""))}>
              Cancel
            </button>
          </div>
          <ErrorText error={del.error} />
        </form>
      )}
    </section>
  );
}
