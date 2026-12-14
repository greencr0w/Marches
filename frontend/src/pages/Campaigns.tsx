import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorText, RoleBadge } from "../components/ui";
import { api } from "../lib/api";
import { useAction, useCampaigns, useMe } from "../lib/queries";
import type { Campaign } from "../lib/types";

export default function Campaigns() {
  const me = useMe().data!;
  const campaigns = useCampaigns();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");

  const join = useAction((c: string) => api.post<Campaign>("/campaigns/join", { code: c }), [["campaigns"]]);
  const create = useAction((n: string) => api.post<Campaign>("/campaigns", { name: n }), [["campaigns"]]);

  const logout = async () => {
    await api.post("/auth/logout");
    qc.setQueryData(["me"], null);
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <header className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">Marches</h1>
        <div className="flex items-center gap-3 text-sm">
          <span>{me.display_name}</span>
          <button className="btn" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>

      <section className="card space-y-2">
        <h2 className="text-xl font-semibold">Your campaigns</h2>
        {campaigns.data?.length === 0 && <Empty>You're not in a campaign yet. Ask your DM for an invite code.</Empty>}
        <ul className="divide-y divide-ink-700/10">
          {campaigns.data?.map((c) => (
            <li key={c.id}>
              <Link to={`/c/${c.id}`} className="flex items-center justify-between py-2 hover:text-moss-700">
                <span className="font-medium">{c.name}</span>
                <RoleBadge role={c.my_role} />
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section className="card space-y-2">
        <h2 className="text-lg font-semibold">Join with an invite code</h2>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            join.mutate(code.trim(), { onSuccess: (c) => nav(`/c/${c.id}`) });
          }}
        >
          <input className="input" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Invite code" />
          <button className="btn btn-primary" disabled={code.trim().length < 4}>
            Join
          </button>
        </form>
        <ErrorText error={join.error} />
      </section>

      {me.is_superuser && (
        <section className="card space-y-2">
          <h2 className="text-lg font-semibold">New campaign</h2>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate(name.trim(), { onSuccess: (c) => nav(`/c/${c.id}`) });
            }}
          >
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Campaign name" />
            <button className="btn btn-primary" disabled={!name.trim()}>
              Create
            </button>
          </form>
          <ErrorText error={create.error} />
        </section>
      )}
    </div>
  );
}
