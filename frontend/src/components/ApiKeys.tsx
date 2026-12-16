import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { useAction } from "../lib/queries";
import { fmtDateTime } from "../lib/time";
import type { Campaign } from "../lib/types";
import { ErrorText } from "./ui";

interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  owner_name: string | null;
  mine: boolean;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  token?: string;
}

/** Keys for outside tools. Each acts as its member in this campaign only, and reads unless it may award rewards. */
export function ApiKeys({ c }: { c: Campaign }) {
  const key = ["api-keys", c.id];
  const keys = useQuery({ queryKey: key, queryFn: () => api.get<ApiKey[]>(`/campaigns/${c.id}/api-keys`) });
  const isDm = c.my_role !== "player";
  const [n, setN] = useState({ name: "", rewards: false, expires: "" });
  const [made, setMade] = useState<ApiKey | null>(null);
  const create = useAction(
    () =>
      api.post<ApiKey>(`/campaigns/${c.id}/api-keys`, {
        name: n.name,
        scopes: n.rewards ? ["read", "rewards"] : ["read"],
        expires_in_days: n.expires ? +n.expires : null,
      }),
    [key],
  );
  const revoke = useAction((id: string) => api.del(`/api-keys/${id}`), [key]);
  const origin = window.location.origin;

  return (
    <section className="card space-y-3">
      <h2 className="text-lg font-semibold">API keys</h2>
      <p className="text-sm text-ink-500">
        For outside tools such as a spreadsheet, a stats page or a script. A key acts as you, in this campaign only, and sees
        exactly what you see. It can only read{isDm ? ", unless you let it award XP and currency" : ""}. Send it as{" "}
        <code>Authorization: Bearer mk_…</code> to <code>{origin}/api/…</code>, for example{" "}
        <code>/api/campaigns/{c.id}/characters</code>.
      </p>
      {made?.token && (
        <div className="space-y-1 rounded border-2 border-moss-600 bg-parchment-200 p-2 text-sm" role="status">
          <p className="font-semibold">Copy “{made.name}” now. Marches won't show it again.</p>
          <div className="flex gap-2">
            <input className="input font-mono text-xs" readOnly value={made.token} onFocus={(e) => e.target.select()} aria-label="New API key" />
            <button className="btn" onClick={() => navigator.clipboard?.writeText(made.token!)}>
              Copy
            </button>
            <button className="btn" onClick={() => setMade(null)}>
              Done
            </button>
          </div>
        </div>
      )}
      {(keys.data?.length ?? 0) > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-ink-500 uppercase">
              <tr>
                <th className="py-1">Name</th>
                {c.my_role === "admin" && <th>Owner</th>}
                <th>Key</th>
                <th>Can</th>
                <th>Last used</th>
                <th className="sr-only">Actions</th>
              </tr>
            </thead>
            <tbody>
              {keys.data!.map((k) => (
                <tr key={k.id} className={`border-t border-ink-700/10 ${k.revoked_at ? "text-ink-500 line-through" : ""}`}>
                  <td className="py-1 pr-2 font-medium">{k.name}</td>
                  {c.my_role === "admin" && <td className="pr-2">{k.mine ? "You" : k.owner_name}</td>}
                  <td className="pr-2 font-mono text-xs">{k.prefix}…</td>
                  <td className="pr-2">
                    {k.scopes.includes("rewards") ? "Read, award rewards" : "Read"}
                    {k.expires_at && <span className="block text-xs text-ink-500">until {fmtDateTime(k.expires_at)}</span>}
                  </td>
                  <td className="pr-2 text-xs">{k.last_used_at ? fmtDateTime(k.last_used_at) : "Never"}</td>
                  <td className="text-right">
                    {!k.revoked_at && (
                      <button
                        className="text-blood-600 underline"
                        onClick={() => confirm(`Revoke “${k.name}”? Tools using it stop working at once.`) && revoke.mutate(k.id)}
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <form
        className="flex flex-wrap items-center gap-2 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate(undefined, {
            onSuccess: (k) => {
              setMade(k);
              setN({ name: "", rewards: false, expires: "" });
            },
          });
        }}
      >
        <input className="input w-48" maxLength={80} placeholder="What it's for" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} />
        <select className="input w-auto" aria-label="Expires" value={n.expires} onChange={(e) => setN({ ...n, expires: e.target.value })}>
          <option value="">Never expires</option>
          <option value="30">Expires in 30 days</option>
          <option value="90">Expires in 90 days</option>
          <option value="365">Expires in a year</option>
        </select>
        {isDm && (
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={n.rewards} onChange={(e) => setN({ ...n, rewards: e.target.checked })} /> Can award XP and currency
          </label>
        )}
        <button className="btn btn-primary" disabled={!n.name.trim() || create.isPending}>
          Make a key
        </button>
      </form>
      <ErrorText error={create.error ?? revoke.error} />
    </section>
  );
}
